/* Inventory modals: restock prefill + batch adjustment */
(function () {
  'use strict';

  if (!window.bootstrap) return;

  var restockEl = document.getElementById('restockModal');
  if (restockEl) {
    var medicineSelect = document.getElementById('restockMedicine');
    var quantity = document.getElementById('restockQuantity');
    var expiry = document.getElementById('restockExpiry');
    var batch = document.getElementById('restockBatch');
    var supplier = document.getElementById('restockSupplier');
    var cost = document.getElementById('restockCost');
    var threshold = document.getElementById('restockThreshold');

    if (expiry) {
      expiry.min = new Date().toISOString().slice(0, 10);
    }

    restockEl.addEventListener('show.bs.modal', function (event) {
      var trigger = event.relatedTarget;
      if (!trigger) return;
      if (trigger.dataset.restockMedicine && medicineSelect) {
        medicineSelect.value = trigger.dataset.restockMedicine;
      }
      if (trigger.dataset.restockBatch && batch) {
        batch.value = trigger.dataset.restockBatch;
      }
      if (trigger.dataset.restockSupplier && supplier) {
        supplier.value = trigger.dataset.restockSupplier;
      }
      if (trigger.dataset.restockCost && cost) {
        cost.value = trigger.dataset.restockCost;
      }
      if (quantity) quantity.focus();
    });

    restockEl.addEventListener('hidden.bs.modal', function () {
      var form = restockEl.querySelector('form');
      if (form) form.reset();
    });

    if (medicineSelect) {
      medicineSelect.addEventListener('change', function () {
        var option = medicineSelect.options[medicineSelect.selectedIndex];
        if (!option) return;
        if (threshold && !threshold.value) threshold.value = option.dataset.threshold || '';
        if (supplier && !supplier.value) supplier.value = option.dataset.supplier || '';
        if (cost && !cost.value) cost.value = option.dataset.cost || '';
      });
    }
  }

  var editEl = document.getElementById('editBatchModal');
  if (editEl) {
    var editForm = document.getElementById('editBatchForm');
    var summary = document.getElementById('editBatchSummary');
    var fields = {
      quantity: document.getElementById('editQuantity'),
      threshold: document.getElementById('editThreshold'),
      expiry: document.getElementById('editExpiry'),
      supplier: document.getElementById('editSupplier'),
      cost: document.getElementById('editCost')
    };

    editEl.addEventListener('show.bs.modal', function (event) {
      var trigger = event.relatedTarget;
      if (!trigger) return;
      if (editForm && trigger.dataset.actionUrl) {
        editForm.action = trigger.dataset.actionUrl;
      }
      if (fields.quantity) fields.quantity.value = trigger.dataset.quantity || '';
      if (fields.threshold) fields.threshold.value = trigger.dataset.threshold || '';
      if (fields.expiry) fields.expiry.value = trigger.dataset.expiry || '';
      if (fields.supplier) fields.supplier.value = trigger.dataset.supplier || '';
      if (fields.cost) fields.cost.value = trigger.dataset.cost || '';
      if (summary) {
        summary.textContent = (trigger.dataset.medicine || '') + ' · batch ' + (trigger.dataset.batch || '');
      }
    });
  }
})();
