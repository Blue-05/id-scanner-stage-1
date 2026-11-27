const API_URL = window.API_BASE_URL || "http://127.0.0.1:8000";
const TOKEN_KEY = "campus_access_token";

document.getElementById("login-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = document.getElementById("login-button");
    const error = document.getElementById("login-error");
    const username = document.getElementById("username").value.trim();
    const password = document.getElementById("password").value;

    error.textContent = "";
    button.disabled = true;
    button.textContent = "Signing in...";

    try {
        const response = await fetch(`${API_URL}/api/auth/login`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ username, password })
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || "Unable to sign in.");

        sessionStorage.setItem(TOKEN_KEY, data.access_token);
        if (data.role === "guard") {
            window.location.replace("/guard/");
        } else if (data.role === "admin") {
            window.location.replace("/admin/");
        } else {
            sessionStorage.removeItem(TOKEN_KEY);
            throw new Error("This account has no supported role.");
        }
    } catch (err) {
        error.textContent = err.message || "Unable to connect to the server.";
        button.disabled = false;
        button.textContent = "Sign in";
    }
});
