const form = document.getElementById("login-form");
const message = document.getElementById("message");

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  showMessage(message, "");
  const button = form.querySelector("button");
  button.disabled = true;

  try {
    const user = await api("POST", "/auth/login", {
      id_number: document.getElementById("id_number").value,
      password: document.getElementById("password").value || null,
    });
    location.href = homePageFor(user.role);
  } catch (error) {
    showMessage(message, error.message);
    button.disabled = false;
  }
});
