/* Dose administration: shared modal + fetch submission */
(function () {
  'use strict';

  var modalEl = document.getElementById('doseModal');
  if (!modalEl || !window.bootstrap) return;

  var modal = bootstrap.Modal.getOrCreateInstance(modalEl);
  var form = document.getElementById('doseForm');
  var actionInput = document.getElementById('doseAction');
  var modeLabel = document.getElementById('doseModalMode');
  var titleEl = document.getElementById('doseModalTitle');
  var submitBtn = document.getElementById('doseSubmit');
  var errorBox = document.getElementById('doseError');
  var vitalsNote = document.getElementById('vitalsRequiredNote');
  var givenPanel = modalEl.querySelector('[data-dose-panel="given"]');
  var reasonPanel = modalEl.querySelector('[data-dose-panel="reason"]');
  var reasonPreset = document.getElementById('reasonPreset');
  var reasonInput = document.getElementById('delayReason');
  var baseUrl = modalEl.dataset.doseBase || '/caregiver/doses';
  var currentAction = 'given';
  var currentSchedule = null;
  var submitting = false;

  function summary(key, value) {
    var node = modalEl.querySelector('[data-summary="' + key + '"]');
    if (node) node.textContent = value;
  }

  function clearError() {
    if (!errorBox) return;
    errorBox.hidden = true;
    errorBox.textContent = '';
  }

  function showError(message) {
    if (!errorBox) {
      window.ElderMed.toast(message, 'danger');
      return;
    }
    errorBox.textContent = message;
    errorBox.hidden = false;
  }

  function setAction(action) {
    currentAction = action;
    if (actionInput) actionInput.value = action;
    var isGiven = action === 'given';
    if (givenPanel) givenPanel.hidden = !isGiven;
    if (reasonPanel) reasonPanel.hidden = isGiven;

    if (isGiven) {
      modeLabel.textContent = 'Record administration';
      titleEl.textContent = 'Mark dose as given';
      submitBtn.className = 'btn btn-success';
      submitBtn.innerHTML = '<i class="fa-solid fa-check me-2"></i>Confirm given';
    } else if (action === 'missed') {
      modeLabel.textContent = 'Escalate dose';
      titleEl.textContent = 'Mark dose as missed';
      submitBtn.className = 'btn btn-danger';
      submitBtn.innerHTML = '<i class="fa-solid fa-ban me-2"></i>Confirm missed';
    } else {
      modeLabel.textContent = 'Reschedule dose';
      titleEl.textContent = 'Mark dose as delayed';
      submitBtn.className = 'btn btn-warning';
      submitBtn.innerHTML = '<i class="fa-solid fa-clock-rotate-left me-2"></i>Confirm delayed';
    }
  }

  function resetPanels() {
    ['bp', 'pulse', 'sugar', 'temp', 'caregiver_remarks', 'delay_reason'].forEach(function (name) {
      form.querySelectorAll('[name="' + name + '"]').forEach(function (input) {
        input.value = '';
        var group = input.closest('[data-dose-panel]');
        if (group && group.hidden && input.name !== 'delay_reason') input.value = '';
      });
    });
    // reason panel shares caregiver_remarks with the given panel - clear both explicitly
    form.querySelectorAll('textarea[name="caregiver_remarks"]').forEach(function (area) { area.value = ''; });
    if (reasonPreset) reasonPreset.value = '';
    if (vitalsNote) vitalsNote.hidden = true;
    clearError();
  }

  document.addEventListener('click', function (event) {
    var button = event.target.closest('[data-dose-btn]');
    if (!button) return;

    currentSchedule = button.dataset.schedule;
    var action = button.dataset.doseBtn;
    var resident = button.dataset.resident || '';
    var room = button.dataset.room || '';
    var code = button.dataset.code || '';
    var medicine = button.dataset.medicine || '';
    var dosage = button.dataset.dosage || '';
    var time = button.dataset.time || '';

    resetPanels();
    setAction(action);
    summary('resident', resident + (room ? ' · Room ' + room : '') + (code ? ' · ' + code : ''));
    summary('medicine', medicine + (dosage ? ' · ' + dosage : ''));
    summary('time', time);

    if (button.dataset.vitals === '1' && action === 'given' && vitalsNote) {
      vitalsNote.hidden = false;
    }

    form.action = baseUrl + '/' + currentSchedule + '/action';
    submitting = false;
    submitBtn.disabled = false;
    modal.show();
    window.setTimeout(function () {
      var focusTarget = action === 'given' ? document.getElementById('vitalBp') : reasonInput;
      if (focusTarget) focusTarget.focus();
    }, 320);
  });

  if (reasonPreset) {
    reasonPreset.addEventListener('change', function () {
      if (!reasonPreset.value) return;
      reasonInput.value = reasonPreset.value;
      reasonInput.focus();
    });
  }

  if (reasonInput) {
    reasonInput.addEventListener('input', clearError);
  }

  form.addEventListener('submit', function (event) {
    if (submitting) {
      event.preventDefault();
      return;
    }
    event.preventDefault();
    clearError();

    if (currentAction !== 'given' && reasonInput && !reasonInput.value.trim()) {
      showError('A reason is mandatory when marking a dose missed or delayed.');
      reasonInput.focus();
      return;
    }

    // ``form.action`` is shadowed by the hidden input named "action", so read the attribute.
    var endpoint = form.getAttribute('action');
    if (!endpoint) {
      showError('Could not resolve the dose endpoint. Please reload and retry.');
      return;
    }

    var data = new FormData(form);
    data.set('action', currentAction);
    var viewParams = new URLSearchParams(window.location.search);
    data.set('view_scope', viewParams.get('scope') || '');
    data.set('view_shift', viewParams.get('shift') || '');
    data.set('view_date', viewParams.get('date') || '');

    submitting = true;
    submitBtn.disabled = true;
    var original = submitBtn.innerHTML;
    submitBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-2"></span>Saving…';

    fetch(endpoint, {
      method: 'POST',
      body: data,
      credentials: 'same-origin',
      headers: {
        'X-Requested-With': 'fetch',
        Accept: 'application/json'
      }
    })
      .then(function (response) {
        return response
          .json()
          .catch(function () {
            return { ok: false, message: 'Unexpected server response. Please reload and retry.' };
          })
          .then(function (payload) {
            return { response: response, payload: payload };
          });
      })
      .then(function (result) {
        if (!result.response.ok || !result.payload.ok) {
          throw new Error(result.payload.message || 'Could not save this dose.');
        }
        var payload = result.payload;
        var card = document.getElementById('dose-' + currentSchedule);
        if (card && payload.card_html) {
          var holder = document.createElement('div');
          holder.innerHTML = payload.card_html.trim();
          if (holder.firstElementChild) card.replaceWith(holder.firstElementChild);
        }
        if (payload.counts) {
          Object.keys(payload.counts).forEach(function (key) {
            document.querySelectorAll('[data-count="' + key + '"]').forEach(function (node) {
              node.textContent = payload.counts[key];
            });
          });
        }
        modal.hide();
        if (window.ElderMedNotifications) {
          // The dose now has an outcome, so stop its reminder immediately.
          window.ElderMedNotifications.resolve(currentSchedule);
        }
        window.ElderMed.toast(payload.message, payload.status === 'given' ? 'success' : 'warning');
      })
      .catch(function (error) {
        showError(error.message || 'Network error. Please retry.');
      })
      .finally(function () {
        submitting = false;
        submitBtn.disabled = false;
        submitBtn.innerHTML = original;
      });
  });
})();
