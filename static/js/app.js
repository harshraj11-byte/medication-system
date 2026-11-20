/* ElderMed shared UI behaviour */
(function () {
  'use strict';

  var ElderMed = (window.ElderMed = window.ElderMed || {});

  /* ---------------------------------------------------------- toast API --- */
  var TOAST_ICONS = {
    success: 'fa-circle-check',
    danger: 'fa-circle-exclamation',
    warning: 'fa-triangle-exclamation',
    info: 'fa-circle-info'
  };
  var TOAST_LABELS = {
    success: 'Success',
    danger: 'Error',
    warning: 'Attention',
    info: 'Info'
  };

  ElderMed.toast = function (message, tone) {
    tone = tone || 'info';
    var area = document.getElementById('toastArea');
    if (!area) return;

    var el = document.createElement('div');
    el.className = 'toast app-toast';
    el.setAttribute('role', 'status');
    el.setAttribute('aria-live', 'polite');
    el.innerHTML =
      '<div class="toast-header tone-' + tone + '">' +
        '<i class="fa-solid ' + (TOAST_ICONS[tone] || TOAST_ICONS.info) + ' me-2"></i>' +
        '<strong class="me-auto">' + (TOAST_LABELS[tone] || 'Info') + '</strong>' +
        '<small>just now</small>' +
        '<button type="button" class="btn-close" data-bs-dismiss="toast" aria-label="Close"></button>' +
      '</div>' +
      '<div class="toast-body"></div>';
    el.querySelector('.toast-body').textContent = message;
    area.appendChild(el);

    if (window.bootstrap && bootstrap.Toast) {
      bootstrap.Toast.getOrCreateInstance(el, { delay: 5600 }).show();
    } else {
      el.classList.add('show');
      setTimeout(function () { el.remove(); }, 5600);
    }
  };

  /* ------------------------------------------------ server rendered toasts - */
  document.querySelectorAll('.app-toast').forEach(function (el) {
    var delay = parseInt(el.dataset.autohide || '5600', 10);
    if (window.bootstrap && bootstrap.Toast) {
      bootstrap.Toast.getOrCreateInstance(el, { delay: delay }).show();
    } else {
      setTimeout(function () { el.remove(); }, delay);
    }
  });

  /* ------------------------------------------------- confirmation dialog -- */
  var confirmEl = document.getElementById('confirmModal');
  if (confirmEl && window.bootstrap) {
    var confirmModal = bootstrap.Modal.getOrCreateInstance(confirmEl);
    var confirmMessage = document.getElementById('confirmModalMessage');
    var confirmAccept = document.getElementById('confirmModalAccept');
    var pendingForm = null;

    document.addEventListener(
      'submit',
      function (event) {
        var form = event.target;
        if (!(form instanceof HTMLFormElement) || !form.dataset.confirm) return;
        if (form.dataset.confirmed === 'true') {
          delete form.dataset.confirmed;
          return;
        }
        event.preventDefault();
        pendingForm = form;
        if (confirmMessage) confirmMessage.textContent = form.dataset.confirm;
        confirmModal.show();
      },
      true
    );

    confirmAccept.addEventListener('click', function () {
      if (!pendingForm) return;
      var form = pendingForm;
      pendingForm = null;
      form.dataset.confirmed = 'true';
      confirmModal.hide();
      if (typeof form.requestSubmit === 'function') {
        form.requestSubmit();
      } else {
        form.submit();
      }
    });

    confirmEl.addEventListener('hidden.bs.modal', function () {
      pendingForm = null;
    });
  }

  /* ------------------------------------------------------- mobile nav ----- */
  var mobileNav = document.getElementById('mobileNav');
  if (mobileNav && window.bootstrap) {
    mobileNav.querySelectorAll('a.side-link').forEach(function (link) {
      link.addEventListener('click', function () {
        var instance = bootstrap.Offcanvas.getInstance(mobileNav);
        if (instance) instance.hide();
      });
    });
  }

  /* ----------------------------------------------------------- tooltips -- */
  if (window.bootstrap && bootstrap.Tooltip) {
    document.querySelectorAll('[data-bs-toggle="tooltip"]').forEach(function (el) {
      bootstrap.Tooltip.getOrCreateInstance(el);
    });
  }

  /* ------------------------------------------------ disable on submit ---- */
  document.querySelectorAll('form[data-single-submit]').forEach(function (form) {
    form.addEventListener('submit', function () {
      var button = form.querySelector('button[type="submit"]');
      if (button) {
        setTimeout(function () { button.disabled = true; }, 0);
      }
    });
  });
})();
