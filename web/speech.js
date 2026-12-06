/**
 * =============================================================================
 * INFRA-AI Speech Service (speech.js)
 * =============================================================================
 * Text-to-speech (read-aloud) with provider abstraction. There is no speech input: the site is typed only.
 * Uses Web Speech API (browser-native) as default provider.
 * Architecture supports swapping to Google Cloud or Azure
 * via environment configuration (ADR-0008: swappable AI providers).
 *
 * Integrates with i18n.js for locale-aware speech:
 *   - Reads INFRA_I18N.getCurrentLang() for active language
 *   - Uses speechLocale from LANGUAGES registry for provider codes
 *   - Syncs when language changes via INFRA_I18N events
 *
 * Privacy (ADR-0011): read-aloud only. The site has no microphone input and records no audio.
 * =============================================================================
 */
(function (root) {
  'use strict';

  // =========================================================================
  // SPEECH LOCALE MAP — maps i18n codes to Web Speech API BCP-47 tags
  // Falls back to LANGUAGES[].speechLocale from i18n.js when available
  // =========================================================================
  var SPEECH_LOCALES = {
    'en': 'en-IN',  'hi': 'hi-IN',  'mr': 'mr-IN',  'kn': 'kn-IN',
    'bn': 'bn-IN',  'gu': 'gu-IN',  'ta': 'ta-IN',  'te': 'te-IN',
    'ml': 'ml-IN',  'pa': 'pa-IN',  'or': 'or-IN',  'as': 'as-IN',
    'ur': 'ur-IN',  'pt': 'pt-BR',  'ru': 'ru-RU',  'zh': 'zh-CN',
    'ar': 'ar-SA',  'id': 'id-ID'
  };

  // =========================================================================
  // PROVIDER DETECTION
  // =========================================================================
  var SpeechSynthesis = root.speechSynthesis;

  function isTTSSupported() {
    return !!SpeechSynthesis;
  }

  function getSpeechLocale(langCode) {
    // Try i18n.js LANGUAGES registry first (exposed as root.InfraI18n)
    if (root.InfraI18n && root.InfraI18n.getLanguageConfig) {
      var config = root.InfraI18n.getLanguageConfig(langCode);
      if (config && config.speechLocale) return config.speechLocale;
    }
    return SPEECH_LOCALES[langCode] || 'en-IN';
  }

  function getCurrentLang() {
    if (root.InfraI18n && root.InfraI18n.getCurrentLang) {
      return root.InfraI18n.getCurrentLang();
    }
    return document.documentElement.lang || 'en';
  }

  // =========================================================================
  // TEXT-TO-SPEECH SERVICE
  // =========================================================================
  function TTSService() {
    this.utterance = null;
    this.isPlaying = false;
    this.isPaused = false;
    this.onStateChange = null;  // callback(state: 'idle'|'playing'|'paused'|'error')
    this.onError = null;        // callback(code, message)
    this._voiceCache = {};
  }

  TTSService.prototype.isAvailable = function () {
    return isTTSSupported();
  };

  TTSService.prototype.speak = function (text, options) {
    var self = this;
    options = options || {};

    if (!this.isAvailable()) {
      this._emitError('not-supported', 'Text-to-speech is not supported in this browser.');
      return;
    }

    if (!text || !text.trim()) {
      this._emitError('empty-text', 'No text provided for speech.');
      return;
    }

    // Stop any current speech
    this.stop();

    var lang = options.lang || getCurrentLang();
    var locale = getSpeechLocale(lang);
    var rate = options.rate || 0.95;
    var pitch = options.pitch || 1.0;

    this.utterance = new SpeechSynthesisUtterance(text);
    this.utterance.lang = locale;
    this.utterance.rate = rate;
    this.utterance.pitch = pitch;

    // Try to find a matching voice
    var voice = this._findVoice(locale);
    if (voice) {
      this.utterance.voice = voice;
    }

    this.utterance.onstart = function () {
      self.isPlaying = true;
      self.isPaused = false;
      self._emitState('playing');
    };

    this.utterance.onend = function () {
      self.isPlaying = false;
      self.isPaused = false;
      self._emitState('idle');
    };

    this.utterance.onerror = function (event) {
      self.isPlaying = false;
      self.isPaused = false;
      if (event.error === 'canceled' || event.error === 'interrupted') {
        self._emitState('idle');
      } else {
        self._emitError(event.error, 'Speech synthesis error: ' + event.error);
      }
    };

    this.utterance.onpause = function () {
      self.isPaused = true;
      self._emitState('paused');
    };

    this.utterance.onresume = function () {
      self.isPaused = false;
      self._emitState('playing');
    };

    SpeechSynthesis.speak(this.utterance);
  };

  TTSService.prototype.pause = function () {
    if (this.isPlaying && !this.isPaused) {
      SpeechSynthesis.pause();
    }
  };

  TTSService.prototype.resume = function () {
    if (this.isPaused) {
      SpeechSynthesis.resume();
    }
  };

  TTSService.prototype.stop = function () {
    SpeechSynthesis.cancel();
    this.isPlaying = false;
    this.isPaused = false;
    this._emitState('idle');
  };

  TTSService.prototype.togglePause = function () {
    if (this.isPaused) {
      this.resume();
    } else if (this.isPlaying) {
      this.pause();
    }
  };

  TTSService.prototype._findVoice = function (locale) {
    if (this._voiceCache[locale]) return this._voiceCache[locale];

    var voices = SpeechSynthesis.getVoices();
    var langPrefix = locale.split('-')[0];
    var match = null;

    // Exact match first
    for (var i = 0; i < voices.length; i++) {
      if (voices[i].lang === locale) {
        match = voices[i];
        break;
      }
    }

    // Prefix match
    if (!match) {
      for (var j = 0; j < voices.length; j++) {
        if (voices[j].lang.startsWith(langPrefix)) {
          match = voices[j];
          break;
        }
      }
    }

    if (match) this._voiceCache[locale] = match;
    return match;
  };

  TTSService.prototype._emitState = function (state) {
    if (this.onStateChange) this.onStateChange(state);
  };

  TTSService.prototype._emitError = function (code, message) {
    this._emitState('error');
    if (this.onError) this.onError(code, message);
  };

  // =========================================================================
  // UI COMPONENT FACTORY
  // =========================================================================

  /**
   * Creates a TTS "Listen" button.
   * @param {Object} opts
   * @param {Function} opts.getText - returns the text to speak
   * @param {HTMLElement} opts.container - element to append button into
   * @param {string} [opts.label] - button label text
   */
  function createListenButton(opts) {
    var tts = new TTSService();

    var btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'speech-listen-btn';
    btn.setAttribute('aria-label', opts.label || 'Listen to this content');
    btn.innerHTML =
      '<span class="material-symbols-outlined speech-listen-icon">volume_up</span>' +
      '<span class="speech-listen-label">' + (opts.label || 'Listen') + '</span>';

    if (!tts.isAvailable()) {
      btn.disabled = true;
      btn.title = 'Text-to-speech not supported';
      btn.classList.add('speech-listen-disabled');
      opts.container.appendChild(btn);
      return { tts: tts, element: btn };
    }

    tts.onStateChange = function (state) {
      btn.classList.remove('speech-listen-playing', 'speech-listen-paused');
      switch (state) {
        case 'playing':
          btn.classList.add('speech-listen-playing');
          btn.querySelector('.speech-listen-icon').textContent = 'pause';
          btn.querySelector('.speech-listen-label').textContent = 'Pause';
          break;
        case 'paused':
          btn.classList.add('speech-listen-paused');
          btn.querySelector('.speech-listen-icon').textContent = 'play_arrow';
          btn.querySelector('.speech-listen-label').textContent = 'Resume';
          break;
        case 'idle':
          btn.querySelector('.speech-listen-icon').textContent = 'volume_up';
          btn.querySelector('.speech-listen-label').textContent = opts.label || 'Listen';
          break;
      }
    };

    tts.onError = function (code, msg) {
      console.warn('[INFRA-AI TTS]', code, msg);
      btn.querySelector('.speech-listen-icon').textContent = 'volume_up';
      btn.querySelector('.speech-listen-label').textContent = opts.label || 'Listen';
    };

    btn.addEventListener('click', function () {
      if (tts.isPlaying && !tts.isPaused) {
        tts.pause();
      } else if (tts.isPaused) {
        tts.resume();
      } else {
        var text = typeof opts.getText === 'function' ? opts.getText() : '';
        if (text) tts.speak(text);
      }
    });

    opts.container.appendChild(btn);
    return { tts: tts, element: btn };
  }

  // =========================================================================
  // CLEANUP ON NAVIGATION
  // =========================================================================
  root.addEventListener('beforeunload', function () {
    if (SpeechSynthesis) SpeechSynthesis.cancel();
  });

  // =========================================================================
  // PUBLIC API
  // =========================================================================
  root.INFRA_SPEECH = {
    TTSService: TTSService,
    createListenButton: createListenButton,
    isTTSSupported: isTTSSupported,
    getSpeechLocale: getSpeechLocale,
    getCurrentLang: getCurrentLang,
    SPEECH_LOCALES: SPEECH_LOCALES
  };

})(typeof window !== 'undefined' ? window : this);
