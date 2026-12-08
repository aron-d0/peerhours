// Pipeline page: the coordinator's "run now" button.
document.addEventListener("DOMContentLoaded", function () {
  const button = document.querySelector("[data-run-pipeline]");
  if (!button) return;
  button.addEventListener("click", function () {
    PH.busy(button, async function () {
      try {
        const data = await PH.api("/pipeline/runs", { method: "POST" });
        const run = data.run;
        PH.toast("Run #" + run.id + ": " + run.records_in + " rows in, " + run.records_out + " stored, " + run.rejected + " rejected.");
        setTimeout(function () { window.location.reload(); }, 900);
      } catch (error) {
        PH.toast(error.message, "error");
      }
    });
  });
});
