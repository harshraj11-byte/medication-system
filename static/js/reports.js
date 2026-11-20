/* Reports compliance chart */
(function () {
  'use strict';
  if (!window.Chart) return;

  var el = document.getElementById('reportTrendData');
  var canvas = document.getElementById('reportTrendChart');
  if (!el || !canvas) return;

  var data;
  try {
    data = JSON.parse(el.textContent);
  } catch (error) {
    return;
  }

  Chart.defaults.font.family = '"Segoe UI", system-ui, -apple-system, sans-serif';
  Chart.defaults.font.size = 11;
  Chart.defaults.color = '#64748b';

  new Chart(canvas, {
    type: 'line',
    data: {
      labels: data.labels,
      datasets: [
        {
          label: 'Compliance %',
          data: data.rates,
          borderColor: '#0ea5e9',
          backgroundColor: 'rgba(14, 165, 233, 0.12)',
          borderWidth: 2.5,
          fill: true,
          tension: 0.35,
          pointRadius: 4,
          pointBackgroundColor: '#fff',
          pointBorderColor: '#1e3a8a',
          pointBorderWidth: 2
        }
      ]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { display: false },
        tooltip: {
          backgroundColor: '#1e3a8a',
          padding: 10,
          cornerRadius: 8,
          callbacks: {
            label: function (context) {
              return 'Compliance: ' + context.parsed.y + '%';
            }
          }
        }
      },
      scales: {
        y: {
          beginAtZero: true,
          max: 100,
          ticks: { stepSize: 25, callback: function (value) { return value + '%'; } },
          grid: { color: '#eef2f7', drawBorder: false }
        },
        x: { grid: { display: false } }
      }
    }
  });
})();
