/* Login helpers: password reveal + demo credential fill */
(function () {
  'use strict';

  document.querySelectorAll('[data-toggle-password]').forEach(function (button) {
    button.addEventListener('click', function () {
      var target = document.querySelector(button.dataset.togglePassword);
      if (!target) return;
      var showing = target.type === 'text';
      target.type = showing ? 'password' : 'text';
      var icon = button.querySelector('i');
      if (icon) {
        icon.className = showing ? 'fa-regular fa-eye' : 'fa-regular fa-eye-slash';
      }
      button.setAttribute('aria-label', showing ? 'Show password' : 'Hide password');
      target.focus();
    });
  });

  var username = document.getElementById('username');
  var password = document.getElementById('password');

  document.querySelectorAll('[data-demo-user]').forEach(function (card) {
    card.addEventListener('click', function () {
      if (!username || !password) return;
      username.value = card.dataset.demoUser || '';
      password.value = card.dataset.demoPass || '';
      password.focus();
      if (window.ElderMed) {
        window.ElderMed.toast('Demo credentials filled - press Sign in.', 'info');
      }
    });
  });
})();
