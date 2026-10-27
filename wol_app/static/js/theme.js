"use strict";
// Loaded synchronously in <head> so the saved theme applies before first paint.
(() => {
  const order = ["system", "light", "dark"];
  const names = {system: "시스템 설정", light: "라이트", dark: "다크"};
  const icons = {
    system: '<circle cx="12" cy="12" r="8" fill="none" stroke="currentColor" stroke-width="1.8"/><path d="M12 4a8 8 0 0 1 0 16z" fill="currentColor"/>',
    light: '<circle cx="12" cy="12" r="4" fill="none" stroke="currentColor" stroke-width="1.8"/><path d="M12 2.5v2.5M12 19v2.5M4.6 4.6l1.8 1.8M17.6 17.6l1.8 1.8M2.5 12H5M19 12h2.5M4.6 19.4l1.8-1.8M17.6 6.4l1.8-1.8" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/>',
    dark: '<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/>',
  };
  let theme = "system";
  try { theme = localStorage.getItem("theme") || "system"; } catch (error) { /* storage blocked */ }
  if (!order.includes(theme)) theme = "system";
  const apply = () => {
    if (theme === "system") document.documentElement.removeAttribute("data-theme");
    else document.documentElement.setAttribute("data-theme", theme);
    document.querySelectorAll("[data-theme-toggle]").forEach(button => {
      const next = order[(order.indexOf(theme) + 1) % order.length];
      button.title = "화면 테마: " + names[theme] + " (누르면 " + names[next] + ")";
      button.querySelector("[data-theme-label]").textContent = "화면 테마: " + names[theme];
      button.querySelector("svg").innerHTML = icons[theme];
    });
  };
  apply();
  document.addEventListener("DOMContentLoaded", () => {
    apply();
    document.querySelectorAll("[data-theme-toggle]").forEach(button => button.addEventListener("click", () => {
      theme = order[(order.indexOf(theme) + 1) % order.length];
      try { localStorage.setItem("theme", theme); } catch (error) { /* storage blocked */ }
      apply();
    }));
  });
})();
