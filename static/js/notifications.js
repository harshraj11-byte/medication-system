/* ElderMed dose reminders: poll due doses, chime and show alert cards.
   Loaded on every signed-in page from base.html so reminders keep working while
   the caregiver is on another screen. */
(function () {
  'use strict';

  var stack = document.getElementById('doseAlertStack');
  if (!stack) return;

  var dueUrl = stack.getAttribute('data-due-url') || '/api/notifications/due';
  var userId = stack.getAttribute('data-user-id') || 'anon';
  var STORAGE_ENABLED = 'eldermed.alertSound.enabled';
  var STORAGE_VOLUME = 'eldermed.alertSound.volume';
  var STORAGE_ACK = 'eldermed.alertSound.acknowledged';
  var POLL_MS = 30000;          // ask the server for due doses every 30 seconds
  var REPEAT_MS = 60000;        // repeat only while a due dose is unacknowledged
  var ACK_TTL_MS = 3 * 24 * 60 * 60 * 1000;

  /* ------------------------------------------------------------ storage --- */
  function readStorage(key) {
    try {
      return window.localStorage.getItem(key);
    } catch (error) {
      return null;
    }
  }

  function writeStorage(key, value) {
    try {
      window.localStorage.setItem(key, value);
    } catch (error) {
      /* private mode - reminders still work for this page */
    }
  }

  var enabled = readStorage(STORAGE_ENABLED) !== 'off';
  var volume = parseFloat(readStorage(STORAGE_VOLUME));
  if (isNaN(volume)) volume = 0.6;
  volume = Math.min(1, Math.max(0, volume));

  var acknowledged = {};
  try {
    acknowledged = JSON.parse(readStorage(STORAGE_ACK) || '{}') || {};
  } catch (error) {
    acknowledged = {};
  }

  function pruneAcknowledged() {
    var cutoff = Date.now() - ACK_TTL_MS;
    Object.keys(acknowledged).forEach(function (key) {
      if (!acknowledged[key] || (acknowledged[key].at || 0) < cutoff) {
        delete acknowledged[key];
      }
    });
  }

  function saveAcknowledged() {
    pruneAcknowledged();
    writeStorage(STORAGE_ACK, JSON.stringify(acknowledged));
  }

  function ackKey(id) {
    return userId + ':' + String(id);
  }

  function isAcknowledged(dose) {
    var entry = acknowledged[ackKey(dose.id)];
    return !!entry && entry.scheduled_at === dose.scheduled_at;
  }

  pruneAcknowledged();

  /* -------------------------------------------------------------- audio --- */
  var AudioCtx = window.AudioContext || window.webkitAudioContext;
  var audioCtx = null;
  var audioReady = false;
  var voices = [];
  var activeAlerts = {};
  var lastChimeAt = 0;

  function hasPendingAlerts() {
    return Object.keys(activeAlerts).some(function (key) {
      return !isAcknowledged(activeAlerts[key].dose);
    });
  }

  function ensureAudio() {
    if (!AudioCtx) return null;
    if (!audioCtx) {
      try {
        audioCtx = new AudioCtx();
      } catch (error) {
        audioCtx = null;
        return null;
      }
    }
    return audioCtx;
  }

  function stopChime() {
    voices.forEach(function (voice) {
      try {
        voice.gain.gain.cancelScheduledValues(0);
        voice.gain.gain.value = 0;
      } catch (error) {}
      try {
        voice.osc.stop();
      } catch (error) {}
    });
    voices = [];
  }

  function playChime(force) {
    if (!enabled && !force) return false;
    var ctx = ensureAudio();
    if (!ctx || ctx.state !== 'running') {
      audioReady = false;
      updateSettingsUi();
      return false;
    }
    audioReady = true;
    stopChime();

    var master = ctx.createGain();
    master.gain.value = 0.45 * volume;
    master.connect(ctx.destination);

    // A soft two-note rising chime (G5 -> C6): gentle but clearly audible.
    var tones = [
      { frequency: 783.99, offset: 0 },
      { frequency: 1046.5, offset: 0.22 }
    ];
    tones.forEach(function (tone) {
      var osc = ctx.createOscillator();
      var gain = ctx.createGain();
      osc.type = 'sine';
      osc.frequency.value = tone.frequency;
      var start = ctx.currentTime + tone.offset;
      gain.gain.setValueAtTime(0.0001, start);
      gain.gain.exponentialRampToValueAtTime(1, start + 0.04);
      gain.gain.exponentialRampToValueAtTime(0.0001, start + 0.55);
      osc.connect(gain);
      gain.connect(master);
      osc.start(start);
      osc.stop(start + 0.6);
      voices.push({ osc: osc, gain: gain });
    });

    window.setTimeout(function () {
      try {
        master.disconnect();
      } catch (error) {}
    }, 1400);
    return true;
  }

  function markAudioReady() {
    var wasReady = audioReady;
    audioReady = true;
    updateSettingsUi();
    if (!wasReady && enabled && hasPendingAlerts()) {
      lastChimeAt = Date.now();
      playChime();
    }
  }

  function unlockAudio() {
    var ctx = ensureAudio();
    if (!ctx) return;
    if (ctx.state === 'running') {
      markAudioReady();
      return;
    }
    if (ctx.resume) {
      ctx
        .resume()
        .then(markAudioReady)
        .catch(function () {});
    }
  }

  function testSound() {
    var ctx = ensureAudio();
    if (!ctx) {
      updateSettingsUi();
      return;
    }
    var play = function () {
      audioReady = ctx.state === 'running';
      updateSettingsUi();
      if (audioReady) {
        playChime(true);
        lastChimeAt = Date.now();
      }
    };
    if (ctx.state === 'running') {
      play();
    } else if (ctx.resume) {
      ctx
        .resume()
        .then(play)
        .catch(function () {});
    }
  }

  document.addEventListener('pointerdown', unlockAudio);
  document.addEventListener('keydown', unlockAudio);

  /* ----------------------------------------------------------- settings --- */
  function updateSettingsUi() {
    document.querySelectorAll('[data-sound-toggle]').forEach(function (input) {
      input.checked = enabled;
    });
    document.querySelectorAll('[data-sound-volume]').forEach(function (input) {
      input.value = Math.round(volume * 100);
    });
    document.querySelectorAll('[data-sound-volume-label]').forEach(function (label) {
      label.textContent = Math.round(volume * 100) + '%';
    });
    document.querySelectorAll('[data-sound-status]').forEach(function (note) {
      if (!enabled) {
        note.textContent = 'Alert sound is off.';
      } else if (!AudioCtx) {
        note.textContent = 'This browser cannot play alert sounds.';
      } else if (!audioReady) {
        note.textContent = 'Click anywhere in the app to enable sound.';
      } else {
        note.textContent = 'Sound ready. Unacknowledged reminders repeat every minute.';
      }
    });
  }

  document.querySelectorAll('[data-sound-toggle]').forEach(function (input) {
    input.addEventListener('change', function () {
      enabled = input.checked;
      writeStorage(STORAGE_ENABLED, enabled ? 'on' : 'off');
      if (!enabled) stopChime();
      updateSettingsUi();
    });
  });

  document.querySelectorAll('[data-sound-volume]').forEach(function (input) {
    input.addEventListener('input', function () {
      volume = Math.min(1, Math.max(0, (parseFloat(input.value) || 0) / 100));
      writeStorage(STORAGE_VOLUME, String(volume));
      updateSettingsUi();
    });
  });

  document.querySelectorAll('[data-sound-test]').forEach(function (button) {
    button.addEventListener('click', function (event) {
      event.preventDefault();
      testSound();
    });
  });

  /* ------------------------------------------------------------- alerts --- */
  function escapeHtml(value) {
    return String(value == null ? '' : value)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function createAlert(dose) {
    var late = dose.minutes_overdue > 0;
    var timing = late
      ? dose.minutes_overdue + ' min overdue'
      : 'Due now';

    var el = document.createElement('article');
    el.className = 'dose-alert' + (late ? ' is-late' : '');
    el.setAttribute('role', 'alert');
    el.setAttribute('data-schedule-id', String(dose.id));
    el.innerHTML =
      '<div class="dose-alert-head">' +
        '<span class="dose-alert-icon"><i class="fa-solid fa-bell"></i></span>' +
        '<div class="dose-alert-title">' +
          '<strong>Medication due</strong>' +
          '<small data-alert-timing>' + escapeHtml(timing) + ' · scheduled ' + escapeHtml(dose.scheduled_time_label) + '</small>' +
          '<small class="dose-alert-muted" data-alert-muted hidden>' +
            '<i class="fa-solid fa-volume-xmark me-1"></i>Muted until this dose is marked' +
          '</small>' +
        '</div>' +
      '</div>' +
      '<div class="dose-alert-body">' +
        '<p class="dose-alert-resident">' + escapeHtml(dose.resident_name) +
          '<span>Room ' + escapeHtml(dose.room) + ' · ' + escapeHtml(dose.resident_code) + '</span>' +
        '</p>' +
        '<div class="dose-alert-meta">' +
          '<div><span>Medicine</span><strong>' + escapeHtml(dose.medicine) + '</strong></div>' +
          '<div><span>Dosage</span><strong>' + escapeHtml(dose.dosage || '—') + '</strong></div>' +
          '<div><span>Time</span><strong>' + escapeHtml(dose.scheduled_time_label) + '</strong></div>' +
        '</div>' +
      '</div>' +
      '<div class="dose-alert-actions">' +
        '<button type="button" class="btn btn-sm btn-light" data-alert-ack>' +
          '<i class="fa-solid fa-check me-1"></i>Acknowledge' +
        '</button>' +
        '<a class="btn btn-sm btn-primary" href="' + escapeHtml(dose.action_url || '/caregiver/doses') + '">' +
          '<i class="fa-solid fa-tablets me-1"></i>Open dose' +
        '</a>' +
      '</div>';

    el.querySelectorAll('[data-alert-ack]').forEach(function (button) {
      button.addEventListener('click', function () {
        acknowledge(dose.id);
      });
    });
    return el;
  }

  function updateAlert(alert, dose) {
    alert.dose = dose;
    var timing = alert.el.querySelector('[data-alert-timing]');
    if (timing) {
      timing.textContent =
        (dose.minutes_overdue > 0 ? dose.minutes_overdue + ' min overdue' : 'Due now') +
        ' · scheduled ' + dose.scheduled_time_label;
    }
  }

  function removeAlert(id) {
    var key = String(id);
    var alert = activeAlerts[key];
    if (!alert) return;
    if (alert.el && alert.el.parentNode) alert.el.parentNode.removeChild(alert.el);
    delete activeAlerts[key];
  }

  function applyAcknowledgedState(alert) {
    if (!alert || !alert.el) return;
    alert.el.classList.add('is-acknowledged');
    var button = alert.el.querySelector('[data-alert-ack]');
    if (button) {
      button.disabled = true;
      button.innerHTML = '<i class="fa-solid fa-check me-1"></i>Acknowledged';
    }
    var note = alert.el.querySelector('[data-alert-muted]');
    if (note) note.hidden = false;
  }

  function acknowledge(id) {
    var key = String(id);
    var alert = activeAlerts[key];
    if (!alert || isAcknowledged(alert.dose)) return;
    acknowledged[ackKey(key)] = {
      scheduled_at: alert.dose.scheduled_at,
      at: Date.now()
    };
    saveAcknowledged();
    applyAcknowledgedState(alert);
    stopChime();
    if (!hasPendingAlerts()) lastChimeAt = 0;
  }

  // Called by doses.js as soon as a dose is marked given / missed / delayed.
  window.ElderMedNotifications = {
    resolve: function (id) {
      if (id === undefined || id === null) return;
      removeAlert(id);
      delete acknowledged[ackKey(id)];
      saveAcknowledged();
      stopChime();
      if (!hasPendingAlerts()) lastChimeAt = 0;
    }
  };

  function render(doses) {
    var seen = {};
    var hasNew = false;

    doses.forEach(function (dose) {
      if (!dose || dose.id === undefined || dose.id === null) return;
      var key = String(dose.id);
      seen[key] = true;
      if (activeAlerts[key]) {
        updateAlert(activeAlerts[key], dose);
        return;
      }
      activeAlerts[key] = { dose: dose, el: createAlert(dose) };
      stack.appendChild(activeAlerts[key].el);
      if (isAcknowledged(dose)) {
        applyAcknowledgedState(activeAlerts[key]);
      } else {
        hasNew = true;
      }
    });

    Object.keys(activeAlerts).forEach(function (key) {
      if (!seen[key]) removeAlert(key);
    });

    var pending = Object.keys(activeAlerts).filter(function (key) {
      return !isAcknowledged(activeAlerts[key].dose);
    }).length;
    if (!pending) {
      lastChimeAt = 0;
      return;
    }
    if (!enabled) return;

    if (hasNew || Date.now() - lastChimeAt >= REPEAT_MS) {
      lastChimeAt = Date.now();
      if (audioReady) {
        playChime();
      } else {
        ensureAudio();
        updateSettingsUi();
      }
    }
  }

  /* ------------------------------------------------------------- polling -- */
  var pollTimer = null;
  var polling = false;

  function schedulePoll() {
    window.clearTimeout(pollTimer);
    pollTimer = window.setTimeout(poll, POLL_MS);
  }

  function poll() {
    if (polling) return;
    polling = true;
    fetch(dueUrl, {
      credentials: 'same-origin',
      cache: 'no-store',
      headers: {
        Accept: 'application/json',
        'X-Requested-With': 'fetch'
      }
    })
      .then(function (response) {
        if (!response.ok) throw new Error('Could not load due doses');
        return response.json();
      })
      .then(function (payload) {
        if (payload && payload.ok) {
          render(Array.isArray(payload.doses) ? payload.doses : []);
        }
      })
      .catch(function () {
        /* keep the last known alerts; the next poll retries */
      })
      .then(function () {
        polling = false;
        schedulePoll();
      });
  }

  document.addEventListener('visibilitychange', function () {
    if (document.visibilityState === 'visible') poll();
  });

  updateSettingsUi();
  poll();
})();
