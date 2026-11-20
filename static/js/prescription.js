/* Prescription form: timing presets, allergy conflict pre-check */
(function () {
  'use strict';

  var residentSelect = document.getElementById('resident_id');
  var medicineSelect = document.getElementById('medicine_id');
  var frequencySelect = document.getElementById('frequency');
  var warning = document.getElementById('allergyWarning');
  var warningText = document.getElementById('allergyWarningText');
  var warningCheckbox = document.getElementById('acknowledge_allergy');
  if (!residentSelect || !medicineSelect) return;

  var TIMING_INPUTS = [1, 2, 3, 4]
    .map(function (index) { return document.querySelector('input[name="timing_' + index + '"]'); })
    .filter(Boolean);

  var PRESETS = {
    once_daily: ['08:00'],
    twice_daily: ['08:00', '20:00'],
    thrice_daily: ['08:00', '14:00', '20:00'],
    as_needed: []
  };

  var FAMILIES = {
    penicillin: ['penicillin', 'amoxicillin', 'ampicillin', 'augmentin', 'amoxil', 'cloxacillin'],
    sulfa: ['sulfa', 'sulfamethoxazole', 'cotrimoxazole', 'co-trimoxazole', 'bactrim', 'sulfadiazine'],
    nsaid: ['ibuprofen', 'diclofenac', 'naproxen', 'ketorolac', 'mefenamic'],
    aspirin: ['aspirin', 'ecosprin', 'disprin', 'acetylsalicylic'],
    cephalosporin: ['cephalexin', 'cefixime', 'ceftriaxone', 'cefuroxime', 'cefazolin'],
    codeine: ['codeine', 'tramadol', 'morphine'],
    statin: ['atorvastatin', 'simvastatin', 'rosuvastatin', 'statin'],
    iodine: ['iodine', 'contrast', 'povidone'],
    latex: ['latex']
  };

  function setTimings(times) {
    TIMING_INPUTS.forEach(function (input, index) {
      input.value = times[index] || '';
    });
    var hint = document.getElementById('timingHint');
    if (hint) {
      hint.textContent = times.length
        ? 'Generated from the selected frequency - adjust individual times if needed.'
        : 'PRN medicine: no fixed dose slots are generated.';
    }
  }

  if (frequencySelect) {
    frequencySelect.addEventListener('change', function () {
      setTimings(PRESETS[frequencySelect.value] || []);
    });
  }

  function selectedOption(select) {
    if (!select.value) return null;
    return select.options[select.selectedIndex] || null;
  }

  function allergyTerms(option) {
    return (option.dataset.allergies || '')
      .split(/[,;/]/)
      .map(function (term) { return term.trim().toLowerCase(); })
      .filter(function (term) { return term && term !== 'none known' && term !== 'none'; });
  }

  function findConflicts() {
    var resident = selectedOption(residentSelect);
    var medicine = selectedOption(medicineSelect);
    if (!resident || !medicine) return [];

    var names = [medicine.dataset.name, medicine.dataset.generic]
      .filter(Boolean)
      .map(function (name) { return name.toLowerCase(); });

    var hits = [];
    allergyTerms(resident).forEach(function (term) {
      var familyKey = Object.keys(FAMILIES).find(function (key) {
        return term.indexOf(key) >= 0 || key.indexOf(term) >= 0;
      });
      var candidates = (familyKey ? FAMILIES[familyKey] : []).concat([term]);
      names.forEach(function (name) {
        var matched = candidates.some(function (candidate) {
          return candidate && (name.indexOf(candidate) >= 0 || candidate.indexOf(name) >= 0);
        });
        if (matched) {
          var text = medicine.dataset.name + ' conflicts with the recorded allergy "' + term + '"';
          if (hits.indexOf(text) === -1) hits.push(text);
        }
      });
    });
    return hits;
  }

  function evaluate() {
    if (!warning) return;
    var conflicts = findConflicts();
    if (conflicts.length) {
      warning.hidden = false;
      if (warningText) warningText.textContent = conflicts.join(' · ');
    } else {
      warning.hidden = true;
      if (warningCheckbox) warningCheckbox.checked = false;
      if (warningText) warningText.textContent = '';
    }
  }

  residentSelect.addEventListener('change', evaluate);
  medicineSelect.addEventListener('change', evaluate);
  evaluate();

  // Keep start/end dates coherent.
  var start = document.getElementById('start_date');
  var end = document.getElementById('end_date');
  if (start && end) {
    start.addEventListener('change', function () {
      if (!start.value) return;
      if (end.value && end.value < start.value) {
        end.value = start.value;
      }
      if (!end.value) {
        var next = new Date(start.value);
        next.setDate(next.getDate() + 30);
        end.value = next.toISOString().slice(0, 10);
      }
    });
  }
})();
