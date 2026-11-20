/* QR scanner for resident badge lookup */
(function () {
  'use strict';

  var readerEl = document.getElementById('qrReader');
  var startBtn = document.getElementById('startScan');
  var stopBtn = document.getElementById('stopScan');
  var statusEl = document.getElementById('scanStatus');
  var overlay = document.getElementById('scanOverlay');
  var input = document.getElementById('scanCodeInput');
  if (!readerEl || !startBtn) return;

  var scanner = null;
  var running = false;

  function setStatus(text) {
    if (statusEl) statusEl.textContent = text;
  }

  function stopScanner() {
    if (!scanner || !running) return Promise.resolve();
    return scanner
      .stop()
      .then(function () {
        return scanner.clear();
      })
      .catch(function () {})
      .then(function () {
        running = false;
        if (overlay) overlay.hidden = false;
        if (startBtn) startBtn.hidden = false;
        if (stopBtn) stopBtn.hidden = true;
        setStatus('Camera stopped');
      });
  }

  function handleDecoded(text) {
    var code = (text || '').trim();
    if (!code) return;
    setStatus('Found ' + code);
    if (input) input.value = code;
    stopScanner().then(function () {
      if (input && input.form) {
        input.form.submit();
      }
    });
  }

  if (!window.Html5Qrcode) {
    startBtn.disabled = true;
    setStatus('Scanner library unavailable - use manual lookup');
    return;
  }

  startBtn.addEventListener('click', function () {
    startBtn.disabled = true;
    setStatus('Requesting camera…');
    scanner = new window.Html5Qrcode('qrReader', { verbose: false });
    scanner
      .start(
        { facingMode: 'environment' },
        { fps: 10, qrbox: { width: 230, height: 230 } },
        handleDecoded,
        function () {
          /* per-frame decode misses are expected */
        }
      )
      .then(function () {
        running = true;
        if (overlay) overlay.hidden = true;
        startBtn.hidden = true;
        startBtn.disabled = false;
        stopBtn.hidden = false;
        setStatus('Scanning for a badge QR…');
      })
      .catch(function (error) {
        startBtn.disabled = false;
        setStatus('Camera unavailable');
        if (window.ElderMed) {
          window.ElderMed.toast(
            'Camera could not start (' + (error && error.message ? error.message : 'permission denied') +
              '). Use the manual lookup instead.',
            'warning'
          );
        }
      });
  });

  if (stopBtn) {
    stopBtn.addEventListener('click', function () {
      stopScanner();
    });
  }

  window.addEventListener('pagehide', function () {
    stopScanner();
  });
})();
