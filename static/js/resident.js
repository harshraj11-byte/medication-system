/* Resident dashboard: emergency call button and live request status. */
(function () {
  'use strict';

  var button = document.querySelector('[data-emergency-call]');
  var statusBox = document.getElementById('residentEmergencyStatus');
  if (!button || !statusBox) return;

  var callUrl = button.getAttribute('data-url');
  var alertsUrl = statusBox.getAttribute('data-alerts-url');
  var csrfMeta = document.querySelector('meta[name="csrf-token"]');
  var csrfToken = csrfMeta ? csrfMeta.getAttribute('content') : '';
  var originalHtml = button.innerHTML;
  var cooldownTimer = null;

  function escapeHtml(value) {
    return String(value == null ? '' : value)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function toneFor(status) {
    if (status === 'pending') return 'danger';
    if (status === 'acknowledged') return 'warning';
    if (status === 'attended') return 'success';
    return 'neutral';
  }

  function showStatus(alert, fallbackMessage) {
    statusBox.classList.remove('d-none');
    if (!alert) {
      statusBox.innerHTML =
        '<span class="status-pill status-info">Request sent</span>' +
        '<span>' + escapeHtml(fallbackMessage || 'Your caregiver has been alerted.') + '</span>';
      return;
    }
    var bits = [];
    bits.push(
      '<span class="status-pill status-' + toneFor(alert.status) + '">' +
      escapeHtml(alert.status_label) + '</span>'
    );
    var text = 'Request sent ' + escapeHtml(alert.created_at_label);
    if (alert.acknowledged_by) {
      text += ' · acknowledged by ' + escapeHtml(alert.acknowledged_by);
    }
    if (alert.attended_by) {
      text += ' · attended by ' + escapeHtml(alert.attended_by);
    }
    bits.push('<span>' + text + '</span>');
    if (alert.response_notes) {
      bits.push('<span class="resident-emergency-response">“' + escapeHtml(alert.response_notes) + '”</span>');
    }
    statusBox.innerHTML = bits.join('');
  }

  function lockButton(seconds) {
    button.disabled = true;
    button.setAttribute('aria-busy', 'true');
    window.clearTimeout(cooldownTimer);
    cooldownTimer = window.setTimeout(function () {
      button.disabled = false;
      button.removeAttribute('aria-busy');
      button.innerHTML = originalHtml;
    }, seconds * 1000);
  }

  function refreshAlerts() {
    if (!alertsUrl) return;
    fetch(alertsUrl, {
      credentials: 'same-origin',
      cache: 'no-store',
      headers: { Accept: 'application/json', 'X-Requested-With': 'fetch' }
    })
      .then(function (response) {
        if (!response.ok) throw new Error('Could not read alert status');
        return response.json();
      })
      .then(function (payload) {
        if (!payload || !payload.ok) return;
        var alerts = Array.isArray(payload.alerts) ? payload.alerts : [];
        if (alerts.length) showStatus(alerts[0]);
        if (!alerts.length || alerts[0].status !== 'pending') {
          window.clearTimeout(cooldownTimer);
          button.disabled = false;
          button.removeAttribute('aria-busy');
        }
      })
      .catch(function () {
        /* keep the last known status */
      });
  }

  button.addEventListener('click', function () {
    if (button.disabled || !callUrl) return;
    lockButton(60);
    statusBox.classList.remove('d-none');
    statusBox.innerHTML =
      '<span class="status-pill status-info">Sending…</span><span>Alerting the caregiver now.</span>';

    fetch(callUrl, {
      method: 'POST',
      credentials: 'same-origin',
      cache: 'no-store',
      headers: {
        Accept: 'application/json',
        'X-Requested-With': 'fetch',
        'X-CSRFToken': csrfToken
      },
      body: new FormData()
    })
      .then(function (response) {
        return response
          .json()
          .catch(function () {
            return {};
          })
          .then(function (payload) {
            return { ok: response.ok, status: response.status, payload: payload };
          });
      })
      .then(function (result) {
        var payload = result.payload || {};
        if (payload.alert) showStatus(payload.alert, payload.message);
        else showStatus(null, payload.message);
        if (!result.ok) {
          lockButton(45);
          statusBox.classList.add('is-duplicate');
        }
        refreshAlerts();
      })
      .catch(function () {
        statusBox.innerHTML =
          '<span class="status-pill status-danger">Not sent</span>' +
          '<span>Could not reach the care team. Please try again, or call the home\'s main number.</span>';
        button.disabled = false;
        button.innerHTML = originalHtml;
      });
  });

  if (alertsUrl) {
    refreshAlerts();
    window.setInterval(function () {
      if (document.visibilityState === 'visible') refreshAlerts();
    }, 20000);
  }
})();
