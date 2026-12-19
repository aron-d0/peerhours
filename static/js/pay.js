// Simulated checkout buttons.
document.addEventListener("DOMContentLoaded", function () {
  "use strict";
  const box = document.querySelector("[data-payment]");
  const id = box.dataset.payment;
  box.querySelectorAll("[data-outcome]").forEach(function (button) {
    button.addEventListener("click", function () {
      PH.busy(button, async function () {
        box.querySelector(".form-error").textContent = "";
        try {
          await PH.api("/payments/" + id + "/simulate", { method: "POST", body: { outcome: button.dataset.outcome } });
          location.href = "/tutee?payment=" + id + (button.dataset.outcome === "failed" ? "&failed=1" : "");
        } catch (error) {
          box.querySelector(".form-error").textContent = error.message;
        }
      });
    });
  });
});
