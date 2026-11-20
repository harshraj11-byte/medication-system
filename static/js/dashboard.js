/* Admin dashboard charts */
(function () {
  'use strict';
  if (!window.Chart) return;

  var NAVY = '#1e3a8a';
  var CYAN = '#0ea5e9';
  var GREEN = '#16a34a';
  var AMBER = '#f59e0b';
  var RED = '#dc2626';

  Chart.defaults.font.family = '"Segoe UI", system-ui, -apple-system, sans-serif';
  Chart.defaults.font.size = 11;
  Chart.defaults.color = '#64748b';

  function readJson(id) {
    var el = document.getElementById(id);
    if (!el) return null;
    try {
      return JSON.parse(el.textContent);
    } catch (error) {
      return null;
    }
  }

  var trend = readJson('trendData');
  var trendCanvas = document.getElementById('trendChart');
  if (trend && trendCanvas) {
    new Chart(trendCanvas, {
      type: 'line',
      data: {
        labels: trend.labels,
        datasets: [
          {
            label: 'Compliance %',
            data: trend.rates,
            borderColor: CYAN,
            backgroundColor: 'rgba(14, 165, 233, 0.12)',
            borderWidth: 2.5,
            fill: true,
            tension: 0.35,
            pointRadius: 4,
            pointHoverRadius: 6,
            pointBackgroundColor: '#fff',
            pointBorderColor: NAVY,
            pointBorderWidth: 2
          }
        ]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: 'index', intersect: false },
        plugins: {
          legend: { display: false },
          tooltip: {
            backgroundColor: NAVY,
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
            ticks: { callback: function (value) { return value + '%'; }, stepSize: 25 },
            grid: { color: '#eef2f7', drawBorder: false }
          },
          x: { grid: { display: false } }
        }
      }
    });
  }

  var donut = readJson('donutData');
  var donutCanvas = document.getElementById('donutChart');
  if (donut && donutCanvas) {
    var total = (donut.given || 0) + (donut.missed || 0) + (donut.delayed || 0) + (donut.pending || 0);
    var centerText = {
      id: 'elderMedCenterText',
      afterDraw: function (chart) {
        if (chart.config.type !== 'doughnut') return;
        var ctx = chart.ctx;
        var area = chart.chartArea;
        if (!area) return;
        var x = (area.left + area.right) / 2;
        var y = (area.top + area.bottom) / 2;
        var due = (donut.given || 0) + (donut.missed || 0);
        var rate = due ? Math.round(((donut.given || 0) * 100) / due) : 0;
        ctx.save();
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        ctx.fillStyle = '#0f172a';
        ctx.font = '700 26px "Segoe UI", system-ui, sans-serif';
        ctx.fillText(rate + '%', x, y - 6);
        ctx.fillStyle = '#64748b';
        ctx.font = '600 10px "Segoe UI", system-ui, sans-serif';
        ctx.fillText('ADHERENCE', x, y + 18);
        ctx.restore();
      }
    };

    new Chart(donutCanvas, {
      type: 'doughnut',
      data: {
        labels: ['Given', 'Missed / overdue', 'Delayed', 'Upcoming'],
        datasets: [
          {
            data: [donut.given || 0, donut.missed || 0, donut.delayed || 0, donut.pending || 0],
            backgroundColor: [GREEN, RED, AMBER, CYAN],
            borderColor: '#fff',
            borderWidth: 3,
            hoverOffset: 6
          }
        ]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        cutout: '70%',
        plugins: {
          legend: { display: false },
          tooltip: {
            backgroundColor: NAVY,
            padding: 10,
            cornerRadius: 8,
            callbacks: {
              label: function (context) {
                var value = context.parsed || 0;
                var share = total ? Math.round((value * 100) / total) : 0;
                return context.label + ': ' + value + ' (' + share + '%)';
              }
            }
          }
        }
      },
      plugins: [centerText]
    });
  }
})();
