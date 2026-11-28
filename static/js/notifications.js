/* ElderMed staff alerts.
   Loaded on every signed-in staff page from base.html.
   - prompts for due medication doses with a gentle chime;
   - raises a louder, repeating siren and a full-screen card for resident
     emergency requests until a caregiver acknowledges them;
   - fills the topbar notification panel from /api/notifications/feed. */
(function () {
  'use strict';

  var stack = document.getElementById('doseAlertStack');
  if (!stack) return;

  var dueUrl = stack.getAttribute('data-due-url') || '/api/notifications/due';
  var userId = stack.getAttribute('data-user-id') || 'anon';
  var panel = document.getElementById('notificationPanel');
  var feedUrl = panel ? panel.getAttribute('data-feed-url') : '/api/notifications/feed';
  var csrfMeta = document.querySelector('meta[name="csrf-token"]');
  var csrfToken = csrfMeta ? csrfMeta.getAttribute('content') : '';

  var STORAGE_ENABLED = 'eldermed.alertSound.enabled';
  var STORAGE_EMERGENCY = 'eldermed.emergencySound.enabled';
  var STORAGE_VOLUME = 'eldermed.alertSound.volume';
  var STORAGE_ACK = 'eldermed.alertSound.acknowledged';
  var POLL_MS = 30000;             // due doses
  var FEED_POLL_MS = 20000;        // emergencies and notifications
  var REPEAT_MS = 60000;           // repeat chime while a dose is unacknowledged
  var EMERGENCY_REPEAT_MS = 15000; // urgent siren interval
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
      /* private mode - alerts still work for this page */
    }
  }

  var enabled = readStorage(STORAGE_ENABLED) !== 'off';
  var emergencyEnabled = readStorage(STORAGE_EMERGENCY) !== 'off';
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
  var sirenVoices = [];
  var activeAlerts = {};
  var lastChimeAt = 0;
  var sirenTimer = null;

  function hasPendingAlerts() {
    return Object.keys(activeAlerts).some(function (key) {
      return !isAcknowledged(activeAlerts[key].dose);
    });
  }

  function hasPendingEmergency() {
    return Object.keys(emergencyById).some(function (key) {
      return emergencyById[key] && emergencyById[key].status === 'pending';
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

  function stopVoices(list) {
    list.forEach(function (voice) {
      try {
        voice.gain.gain.cancelScheduledValues(0);
        voice.gain.gain.value = 0;
      } catch (error) {}
      try {
        voice.osc.stop();
      } catch (error) {}
    });
    list.length = 0;
  }

  function stopChime() {
    stopVoices(voices);
  }

  function playChime(force) {
    if (!enabled && !force) return false;
    if (hasPendingEmergency() && !force) return false;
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

  // Three urgent descending pulses, deliberately harsher than the dose chime.
  function playSiren(force) {
    if (!emergencyEnabled && !force) return false;
    var ctx = ensureAudio();
    if (!ctx || ctx.state !== 'running') {
      audioReady = false;
      updateSettingsUi();
      return false;
    }
    audioReady = true;
    stopChime();
    stopVoices(sirenVoices);

    var master = ctx.createGain();
    master.gain.value = 0.55 * volume;
    master.connect(ctx.destination);

    [0, 0.34, 0.68].forEach(function (offset, index) {
      var osc = ctx.createOscillator();
      var gain = ctx.createGain();
      osc.type = 'square';
      var start = ctx.currentTime + offset;
      osc.frequency.setValueAtTime(index % 2 === 0 ? 960 : 700, start);
      osc.frequency.linearRampToValueAtTime(index % 2 === 0 ? 700 : 960, start + 0.22);
      gain.gain.setValueAtTime(0.0001, start);
      gain.gain.exponentialRampToValueAtTime(1, start + 0.02);
      gain.gain.setValueAtTime(1, start + 0.18);
      gain.gain.exponentialRampToValueAtTime(0.0001, start + 0.28);
      osc.connect(gain);
      gain.connect(master);
      osc.start(start);
      osc.stop(start + 0.3);
      sirenVoices.push({ osc: osc, gain: gain });
    });

    window.setTimeout(function () {
      try {
        master.disconnect();
      } catch (error) {}
    }, 1600);
    return true;
  }

  function stopSiren() {
    if (sirenTimer) {
      window.clearInterval(sirenTimer);
      sirenTimer = null;
    }
    stopVoices(sirenVoices);
  }

  function startSiren() {
    if (!emergencyEnabled || !hasPendingEmergency()) return;
    if (audioReady) playSiren();
    if (sirenTimer) return;
    sirenTimer = window.setInterval(function () {
      if (!emergencyEnabled || !hasPendingEmergency()) {
        stopSiren();
        return;
      }
      if (audioReady) playSiren();
    }, EMERGENCY_REPEAT_MS);
  }

  function markAudioReady() {
    var wasReady = audioReady;
    audioReady = true;
    updateSettingsUi();
    if (!wasReady && emergencyEnabled && hasPendingEmergency()) {
      playSiren();
      startSiren();
      return;
    }
    if (!wasReady && enabled && hasPendingAlerts() && !hasPendingEmergency()) {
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

  function testChime() {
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
      ctx.resume().then(play).catch(function () {});
    }
  }

  function testSiren() {
    var ctx = ensureAudio();
    if (!ctx) {
      updateSettingsUi();
      return;
    }
    var play = function () {
      audioReady = ctx.state === 'running';
      updateSettingsUi();
      if (audioReady) playSiren(true);
    };
    if (ctx.state === 'running') {
      play();
    } else if (ctx.resume) {
      ctx.resume().then(play).catch(function () {});
    }
  }

  document.addEventListener('pointerdown', unlockAudio);
  document.addEventListener('keydown', unlockAudio);

  /* ----------------------------------------------------------- settings --- */
  function updateSettingsUi() {
    document.querySelectorAll('[data-sound-toggle]').forEach(function (input) {
      input.checked = enabled;
    });
    document.querySelectorAll('[data-emergency-sound-toggle]').forEach(function (input) {
      input.checked = emergencyEnabled;
    });
    document.querySelectorAll('[data-sound-volume]').forEach(function (input) {
      input.value = Math.round(volume * 100);
    });
    document.querySelectorAll('[data-sound-volume-label]').forEach(function (label) {
      label.textContent = Math.round(volume * 100) + '%';
    });
    document.querySelectorAll('[data-sound-status]').forEach(function (note) {
      if (!enabled && !emergencyEnabled) {
        note.textContent = 'All alert sounds are off.';
      } else if (!AudioCtx) {
        note.textContent = 'This browser cannot play alert sounds.';
      } else if (!audioReady) {
        note.textContent = 'Click anywhere in the app to enable sound.';
      } else {
        note.textContent = 'Sound ready. Emergencies override dose chimes until acknowledged.';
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

  document.querySelectorAll('[data-emergency-sound-toggle]').forEach(function (input) {
    input.addEventListener('change', function () {
      emergencyEnabled = input.checked;
      writeStorage(STORAGE_EMERGENCY, emergencyEnabled ? 'on' : 'off');
      if (emergencyEnabled) {
        if (hasPendingEmergency()) startSiren();
      } else {
        stopSiren();
      }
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
      testChime();
    });
  });

  document.querySelectorAll('[data-emergency-sound-test]').forEach(function (button) {
    button.addEventListener('click', function (event) {
      event.preventDefault();
      testSiren();
    });
  });

  /* ------------------------------------------------------------- helpers --- */
  function escapeHtml(value) {
    return String(value == null ? '' : value)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function showToast(message, tone) {
    var area = document.getElementById('toastArea');
    if (!area) return;
    var safeTone = tone === 'danger' ? 'danger' : tone === 'warning' ? 'warning' : tone === 'success' ? 'success' : 'info';
    var icon = safeTone === 'success' ? 'fa-circle-check' : safeTone === 'danger' || safeTone === 'warning' ? 'fa-circle-exclamation' : 'fa-circle-info';
    var toast = document.createElement('div');
    toast.className = 'toast app-toast show';
    toast.setAttribute('role', 'status');
    toast.innerHTML =
      '<div class="toast-header tone-' + safeTone + '">' +
        '<i class="fa-solid ' + icon + ' me-2"></i>' +
        '<strong class="me-auto">' + (safeTone === 'danger' ? 'Attention' : 'ElderMed') + '</strong>' +
        '<button type="button" class="btn-close" data-toast-close aria-label="Close"></button>' +
      '</div>' +
      '<div class="toast-body"></div>';
    toast.querySelector('.toast-body').textContent = message;
    toast.querySelector('[data-toast-close]').addEventListener('click', function () {
      toast.remove();
    });
    area.appendChild(toast);
    window.setTimeout(function () {
      toast.remove();
    }, 6000);
  }

  function postAction(url, formData) {
    return fetch(url, {
      method: 'POST',
      credentials: 'same-origin',
      cache: 'no-store',
      headers: {
        Accept: 'application/json',
        'X-Requested-With': 'fetch',
        'X-CSRFToken': csrfToken
      },
      body: formData || new FormData()
    }).then(function (response) {
      return response
        .json()
        .catch(function () {
          return {};
        })
        .then(function (payload) {
          if (!response.ok || payload.ok === false) {
            throw new Error(payload.message || 'The action could not be completed.');
          }
          return payload;
        });
    });
  }

  /* ------------------------------------------------------- dose alerts --- */
  function createAlert(dose) {
    var late = dose.minutes_overdue > 0;
    var timing = late ? dose.minutes_overdue + ' min overdue' : 'Due now';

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
    // Keep the confirmation visible briefly, then clear the floating card. The
    // dose remains in the notification centre and on the dose board.
    window.setTimeout(function () {
      removeAlert(id);
    }, 1200);
  }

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
      // Acknowledged doses stay available in the notification centre but must
      // not cover the page indefinitely in the floating alert stack.
      if (isAcknowledged(dose)) {
        removeAlert(key);
        return;
      }
      if (activeAlerts[key]) {
        updateAlert(activeAlerts[key], dose);
        return;
      }
      activeAlerts[key] = { dose: dose, el: createAlert(dose) };
      stack.appendChild(activeAlerts[key].el);
      hasNew = true;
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
    if (!enabled || hasPendingEmergency()) return;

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

  /* ------------------------------------------------------ emergency cards --- */
  var emergencyLayer = document.getElementById('emergencyAlertLayer');
  var emergencyById = {};
  var currentAttend = null;

  function emergencyCard(alert) {
    var isPending = alert.status === 'pending';
    var escalated = alert.escalated
      ? '<p class="emergency-escalated"><i class="fa-solid fa-arrow-up-right-dots me-1"></i>Escalated to ' +
        escapeHtml(alert.escalated_to || 'senior staff') + ' at ' + escapeHtml(alert.escalated_at_label || '') + '</p>'
      : '';
    return (
      '<article class="emergency-card ' + (isPending ? 'is-pending' : 'is-acknowledged') + '" data-alert-id="' + alert.id + '">' +
        '<div class="emergency-card-top">' +
          '<span class="emergency-flag"><i class="fa-solid fa-triangle-exclamation me-2"></i>' +
            (isPending ? 'EMERGENCY' : 'ACKNOWLEDGED') + '</span>' +
          '<span class="emergency-time">' + escapeHtml(alert.created_at_label) + '</span>' +
        '</div>' +
        '<h3>' + escapeHtml(alert.resident_name) + ' · Room ' + escapeHtml(alert.room) + '</h3>' +
        '<p class="emergency-message">' + escapeHtml(alert.message) + '</p>' +
        '<p class="emergency-meta">' +
          '<span><i class="fa-solid fa-user-nurse me-1"></i>' + escapeHtml(alert.assigned_caregiver) + '</span>' +
          '<span><i class="fa-solid fa-stopwatch me-1"></i>' + alert.age_minutes + ' min ago</span>' +
          '<span><i class="fa-solid fa-user me-1"></i>Raised by ' + escapeHtml(alert.requested_by) + '</span>' +
        '</p>' +
        escalated +
        (alert.status === 'acknowledged'
          ? '<p class="emergency-ack-note"><i class="fa-solid fa-check me-1"></i>Acknowledged by ' +
            escapeHtml(alert.acknowledged_by || 'staff') + ' at ' +
            escapeHtml(alert.acknowledged_at_label || '') + '. Please attend now.</p>'
          : '') +
        '<div class="emergency-actions">' +
          (isPending
            ? '<button type="button" class="btn btn-light" data-emergency-ack="' +
              escapeHtml(alert.acknowledge_url) + '"><i class="fa-solid fa-check me-2"></i>Acknowledge</button>'
            : '') +
          '<button type="button" class="btn btn-danger" data-emergency-attend="' + alert.id + '">' +
            '<i class="fa-solid fa-kit-medical me-2"></i>Mark attended</button>' +
          '<a class="btn btn-outline-light" href="' + escapeHtml(alert.history_url) + '">History</a>' +
        '</div>' +
      '</article>'
    );
  }

  function renderEmergencyAlerts(alerts) {
    if (!emergencyLayer) return;
    emergencyById = {};
    (alerts || []).forEach(function (alert) {
      emergencyById[String(alert.id)] = alert;
    });

    var open = (alerts || []).filter(function (alert) {
      return alert.status === 'pending' || alert.status === 'acknowledged';
    });
    if (!open.length) {
      emergencyLayer.classList.add('d-none');
      emergencyLayer.innerHTML = '';
      stopSiren();
      return;
    }

    emergencyLayer.classList.remove('d-none');
    var pending = open.some(function (alert) {
      return alert.status === 'pending';
    });
    emergencyLayer.innerHTML =
      '<div class="emergency-panel" role="alertdialog" aria-modal="true" aria-label="Emergency caregiver request">' +
        '<div class="emergency-panel-head">' +
          '<span class="emergency-siren"><i class="fa-solid fa-tower-broadcast"></i></span>' +
          '<div><strong>' + (pending ? 'Emergency caregiver request' : 'Alert acknowledged — attend now') + '</strong>' +
            '<small>' + (pending ? 'Please attend immediately. The siren continues until acknowledged.' : 'The siren has stopped. Record what you did to help.') + '</small></div>' +
        '</div>' +
        '<div class="emergency-cards">' + open.map(emergencyCard).join('') + '</div>' +
        '<p class="emergency-disclaimer"><i class="fa-solid fa-circle-info me-1"></i>' +
          'This alert is not a substitute for emergency services. Call local emergency services if the resident is in danger.</p>' +
      '</div>';

    emergencyLayer.querySelectorAll('[data-emergency-ack]').forEach(function (button) {
      button.addEventListener('click', function () {
        var url = button.getAttribute('data-emergency-ack');
        button.disabled = true;
        postAction(url)
          .then(function (payload) {
            showToast(payload.message || 'Emergency acknowledged.', 'success');
            stopSiren();
            pollFeed();
          })
          .catch(function (error) {
            button.disabled = false;
            showToast(error.message, 'danger');
          });
      });
    });

    emergencyLayer.querySelectorAll('[data-emergency-attend]').forEach(function (button) {
      button.addEventListener('click', function () {
        var alert = emergencyById[String(button.getAttribute('data-emergency-attend'))];
        if (!alert) return;
        openAttendModal(alert);
      });
    });

    if (pending) {
      startSiren();
    } else {
      stopSiren();
    }
  }

  function openAttendModal(alert) {
    currentAttend = alert;
    var modalEl = document.getElementById('emergencyAttendModal');
    var form = document.getElementById('emergencyAttendForm');
    if (!modalEl || !form || !window.bootstrap) return;
    form.reset();
    var name = modalEl.querySelector('[data-attend-resident]');
    if (name) {
      name.textContent = alert.resident_name + ' · Room ' + alert.room;
    }
    window.bootstrap.Modal.getOrCreateInstance(modalEl).show();
  }

  (function bindAttendForm() {
    var form = document.getElementById('emergencyAttendForm');
    if (!form) return;
    form.addEventListener('submit', function (event) {
      event.preventDefault();
      if (!currentAttend) return;
      var button = form.querySelector('[type="submit"]');
      if (button) button.disabled = true;
      var data = new FormData(form);
      postAction(currentAttend.attend_url, data)
        .then(function (payload) {
          showToast(payload.message || 'Response saved.', 'success');
          var modalEl = document.getElementById('emergencyAttendModal');
          if (modalEl && window.bootstrap) {
            window.bootstrap.Modal.getOrCreateInstance(modalEl).hide();
          }
          currentAttend = null;
          stopSiren();
          pollFeed();
        })
        .catch(function (error) {
          showToast(error.message, 'danger');
        })
        .then(function () {
          if (button) button.disabled = false;
        });
    });
  })();

  /* --------------------------------------------------- notification panel --- */
  var KIND_LABELS = {
    prescription_upload: 'Prescription',
    missed_dose: 'Missed dose',
    emergency: 'Emergency',
    system: 'System'
  };

  function notificationItem(note) {
    var kind = KIND_LABELS[note.kind] || 'Notice';
    var actions = '';
    if (note.status === 'pending') {
      actions += '<button type="button" class="btn btn-sm btn-light" data-note-ack="' +
        escapeHtml(note.acknowledge_url) + '">Acknowledge</button>';
    }
    if (note.status !== 'resolved') {
      actions += '<button type="button" class="btn btn-sm btn-outline-primary" data-note-resolve="' +
        escapeHtml(note.resolve_url) + '">Resolve</button>';
    }
    return (
      '<article class="notif-item">' +
        '<div class="notif-item-top">' +
          '<span class="notif-kind">' + escapeHtml(kind) + '</span>' +
          '<span class="notif-time">' + escapeHtml(note.created_at_label) + '</span>' +
        '</div>' +
        '<p class="notif-title">' + escapeHtml(note.title) + '</p>' +
        '<p class="notif-message">' + escapeHtml(note.message) + '</p>' +
        (actions ? '<div class="notif-actions">' + actions + '</div>' : '') +
        (note.link_url
          ? '<a class="notif-link" href="' + escapeHtml(note.link_url) + '">Open record <i class="fa-solid fa-arrow-right ms-1"></i></a>'
          : '') +
      '</article>'
    );
  }

  function emergencyPanelItem(alert) {
    var actions =
      (alert.status === 'pending'
        ? '<button type="button" class="btn btn-sm btn-light" data-emergency-ack="' +
          escapeHtml(alert.acknowledge_url) + '">Acknowledge</button>'
        : '') +
      '<button type="button" class="btn btn-sm btn-danger" data-emergency-attend="' + alert.id + '">Attend</button>';
    return (
      '<article class="notif-item notif-emergency">' +
        '<div class="notif-item-top">' +
          '<span class="notif-kind danger">' + escapeHtml(alert.status_label) + ' emergency</span>' +
          '<span class="notif-time">' + escapeHtml(alert.created_at_label) + '</span>' +
        '</div>' +
        '<p class="notif-title">' + escapeHtml(alert.resident_name) + ' · Room ' + escapeHtml(alert.room) + '</p>' +
        '<p class="notif-message">' + escapeHtml(alert.message) + '</p>' +
        '<div class="notif-actions">' + actions + '</div>' +
      '</article>'
    );
  }

  function renderFeed(data) {
    var summary = data.summary || {};
    var badge = document.querySelector('[data-notif-badge]');
    var badgeCount = (summary.emergency_pending || 0) + (summary.notifications || 0);
    if (badge) {
      badge.textContent = badgeCount > 99 ? '99+' : String(badgeCount);
      badge.classList.toggle('d-none', badgeCount === 0);
    }
    var overdueBadge = document.querySelector('[data-notif-overdue]');
    if (overdueBadge) {
      overdueBadge.textContent = String(summary.overdue || 0);
      overdueBadge.hidden = !summary.overdue;
    }

    var list = document.querySelector('[data-notif-list]');
    if (!list) return;
    var html = '';
    var openAlerts = (data.alerts || []).filter(function (alert) {
      return alert.status === 'pending' || alert.status === 'acknowledged';
    });
    if (openAlerts.length) {
      html += '<div class="notif-section-label">Emergency requests</div>';
      html += openAlerts.slice(0, 4).map(emergencyPanelItem).join('');
    }
    var notes = data.notifications || [];
    if (notes.length) {
      html += '<div class="notif-section-label">Care updates</div>';
      html += notes.slice(0, 6).map(notificationItem).join('');
    }
    var watch = data.watch || [];
    if (watch.length) {
      html += '<div class="notif-section-label">Stock watch</div>';
      watch.forEach(function (item) {
        html +=
          '<a class="notif-watch" href="' + escapeHtml(item.link_url) + '">' +
            '<i class="fa-solid ' + (item.kind === 'expiry' ? 'fa-calendar-xmark' : 'fa-triangle-exclamation') + '"></i>' +
            '<span><strong>' + escapeHtml(item.title) + '</strong><small>' + escapeHtml(item.message) + '</small></span>' +
          '</a>';
      });
    }
    if (!html) {
      html =
        '<div class="notif-empty">' +
          '<i class="fa-regular fa-circle-check"></i>' +
          '<strong>You are all caught up</strong>' +
          '<small>No emergencies, care updates or stock warnings right now.</small>' +
        '</div>';
    }
    list.innerHTML = html;

    list.querySelectorAll('[data-note-ack]').forEach(function (button) {
      button.addEventListener('click', function () {
        button.disabled = true;
        postAction(button.getAttribute('data-note-ack'))
          .then(function (payload) {
            showToast(payload.message || 'Notification acknowledged.', 'success');
            pollFeed();
          })
          .catch(function (error) {
            button.disabled = false;
            showToast(error.message, 'danger');
          });
      });
    });
    list.querySelectorAll('[data-note-resolve]').forEach(function (button) {
      button.addEventListener('click', function () {
        button.disabled = true;
        postAction(button.getAttribute('data-note-resolve'))
          .then(function (payload) {
            showToast(payload.message || 'Notification resolved.', 'success');
            pollFeed();
          })
          .catch(function (error) {
            button.disabled = false;
            showToast(error.message, 'danger');
          });
      });
    });
    list.querySelectorAll('[data-emergency-ack]').forEach(function (button) {
      button.addEventListener('click', function () {
        button.disabled = true;
        postAction(button.getAttribute('data-emergency-ack'))
          .then(function (payload) {
            showToast(payload.message || 'Emergency acknowledged.', 'success');
            stopSiren();
            pollFeed();
          })
          .catch(function (error) {
            button.disabled = false;
            showToast(error.message, 'danger');
          });
      });
    });
    list.querySelectorAll('[data-emergency-attend]').forEach(function (button) {
      button.addEventListener('click', function () {
        var alert = emergencyById[String(button.getAttribute('data-emergency-attend'))];
        if (alert) openAttendModal(alert);
      });
    });
  }

  /* ------------------------------------------------------------- polling --- */
  var pollTimer = null;
  var feedTimer = null;
  var polling = false;
  var feedPolling = false;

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

  function scheduleFeedPoll() {
    window.clearTimeout(feedTimer);
    feedTimer = window.setTimeout(pollFeed, FEED_POLL_MS);
  }

  function pollFeed() {
    if (feedPolling) return;
    feedPolling = true;
    fetch(feedUrl, {
      credentials: 'same-origin',
      cache: 'no-store',
      headers: {
        Accept: 'application/json',
        'X-Requested-With': 'fetch'
      }
    })
      .then(function (response) {
        if (!response.ok) throw new Error('Could not load notifications');
        return response.json();
      })
      .then(function (payload) {
        if (!payload || !payload.ok) return;
        renderEmergencyAlerts(payload.alerts || []);
        renderFeed(payload);
      })
      .catch(function () {
        /* keep the last panel state; the next poll retries */
      })
      .then(function () {
        feedPolling = false;
        scheduleFeedPoll();
      });
  }

  document.addEventListener('visibilitychange', function () {
    if (document.visibilityState === 'visible') {
      poll();
      pollFeed();
    }
  });

  updateSettingsUi();
  poll();
  pollFeed();
})();
