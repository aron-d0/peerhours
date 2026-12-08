// Log-in and sign-up forms.
document.addEventListener("DOMContentLoaded", function () {
  const loginForm = document.getElementById("login-form");
  if (loginForm) {
    loginForm.addEventListener("submit", function (event) {
      event.preventDefault();
      const button = loginForm.querySelector("[type=submit]");
      PH.busy(button, async function () {
        PH.clearErrors(loginForm);
        try {
          const data = await PH.api("/auth/login", { method: "POST", body: PH.formToObject(loginForm), allow401: true });
          window.location.href = loginForm.dataset.next || data.redirect;
        } catch (error) {
          PH.showErrors(loginForm, error);
        }
      });
    });
  }

  // One-click sample log-ins: fill in that account's e-mail and password,
  // then submit the form, so it goes through the same log-in as typing them.
  document.querySelectorAll("[data-sample-email]").forEach(function (button) {
    button.addEventListener("click", function () {
      loginForm.elements.email.value = button.dataset.sampleEmail;
      loginForm.elements.password.value = button.dataset.samplePassword;
      loginForm.requestSubmit();
    });
  });

  const registerForm = document.getElementById("register-form");
  if (registerForm) {
    registerForm.addEventListener("submit", function (event) {
      event.preventDefault();
      const button = registerForm.querySelector("[type=submit]");
      PH.busy(button, async function () {
        PH.clearErrors(registerForm);
        const body = PH.formToObject(registerForm);
        body.year_level = body.year_level ? Number(body.year_level) : "";
        try {
          const data = await PH.api("/auth/register", { method: "POST", body: body });
          window.location.href = data.redirect + "?welcome=1";
        } catch (error) {
          PH.showErrors(registerForm, error);
        }
      });
    });
  }
});
