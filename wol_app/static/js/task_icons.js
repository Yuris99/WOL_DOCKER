"use strict";
// Icons and icon colours a task may choose (action.icon / action.color). Unknown or missing values
// fall back to the icon for the task's kind and the muted ink, so older agent catalogs still render.
// Every icon is drawn on a 24px grid with one 1.8px round stroke; colours are CSS tokens (--t-<id>).
window.TaskIcons = (() => {
  const icons = {
    window:   {label: "프로그램", svg: '<rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/><path d="M3.5 9h17"/>'},
    folder:   {label: "폴더", svg: '<path d="M3.5 7.5a2 2 0 0 1 2-2h4l2 2.5h7a2 2 0 0 1 2 2v7.5a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/>'},
    terminal: {label: "스크립트", svg: '<path d="m5 8 4 4-4 4M12 17h7"/>'},
    server:   {label: "서버", svg: '<rect x="4" y="4" width="16" height="7" rx="1.5"/><rect x="4" y="13" width="16" height="7" rx="1.5"/><path d="M8 7.5h.01M8 16.5h.01"/>'},
    browser:  {label: "브라우저", svg: '<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c2.4 2.6 3.5 5.4 3.5 8.5s-1.1 5.9-3.5 8.5c-2.4-2.6-3.5-5.4-3.5-8.5s1.1-5.9 3.5-8.5z"/>'},
    code:     {label: "코드", svg: '<path d="m8.5 8-4 4 4 4M15.5 8l4 4-4 4M13.5 5.5l-3 13"/>'},
    remote:   {label: "원격 접속", svg: '<rect x="3.5" y="4.5" width="17" height="11" rx="2"/><path d="M9 19.5h6M12 15.5v4M10.5 8l3 2-3 2"/>'},
    chat:     {label: "메신저", svg: '<path d="M5 5.5h14a1.5 1.5 0 0 1 1.5 1.5v8.5A1.5 1.5 0 0 1 19 17h-9l-4.5 3.5V17H5a1.5 1.5 0 0 1-1.5-1.5V7A1.5 1.5 0 0 1 5 5.5z"/>'},
    mail:     {label: "메일", svg: '<rect x="3.5" y="5.5" width="17" height="13" rx="2"/><path d="m4 7 8 6 8-6"/>'},
    music:    {label: "음악", svg: '<path d="M9 18V6l10-2v12"/><circle cx="6.5" cy="18" r="2.5"/><circle cx="16.5" cy="16" r="2.5"/>'},
    video:    {label: "영상", svg: '<rect x="3.5" y="6" width="12" height="12" rx="2"/><path d="m15.5 10.5 5-3v9l-5-3"/>'},
    game:     {label: "게임", svg: '<path d="M7 8h10a4 4 0 0 1 3.9 4.8l-.8 3.7a2 2 0 0 1-3.4.9L14.5 15h-5l-2.2 2.4a2 2 0 0 1-3.4-.9l-.8-3.7A4 4 0 0 1 7 8z"/><path d="M8 11v3M6.5 12.5h3M15.5 12h.01M17.5 13.5h.01"/>'},
    download: {label: "다운로드", svg: '<path d="M12 4v11M7.5 10.5 12 15l4.5-4.5M5 19.5h14"/>'},
    cloud:    {label: "클라우드", svg: '<path d="M7 18.5h10a4 4 0 0 0 .6-8A5.5 5.5 0 0 0 7 9.6a4.5 4.5 0 0 0 0 8.9z"/>'},
    backup:   {label: "백업", svg: '<rect x="3.5" y="4.5" width="17" height="4.5" rx="1"/><path d="M5 9v9.5A1.5 1.5 0 0 0 6.5 20h11a1.5 1.5 0 0 0 1.5-1.5V9M10 13h4"/>'},
    database: {label: "데이터베이스", svg: '<ellipse cx="12" cy="6" rx="7" ry="2.5"/><path d="M5 6v12c0 1.4 3.1 2.5 7 2.5s7-1.1 7-2.5V6M5 12c0 1.4 3.1 2.5 7 2.5s7-1.1 7-2.5"/>'},
    document: {label: "문서", svg: '<path d="M7 3.5h7l4.5 4.5v12.5H7a1.5 1.5 0 0 1-1.5-1.5V5A1.5 1.5 0 0 1 7 3.5z"/><path d="M13.5 3.5v5h5M9 13h6M9 16.5h6"/>'},
    note:     {label: "메모", svg: '<path d="m15.5 4.5 4 4L9 19l-4.5 1 1-4.5z"/>'},
    image:    {label: "이미지", svg: '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><circle cx="9" cy="9.5" r="1.8"/><path d="m4 17 5-5 4 4 2.5-2.5L20 18"/>'},
    calendar: {label: "일정", svg: '<rect x="3.5" y="5" width="17" height="15" rx="2"/><path d="M3.5 10h17M8 3v4M16 3v4"/>'},
    chart:    {label: "차트", svg: '<path d="M4 20h16M7 16v-4M12 16V8M17 16V9"/>'},
    lock:     {label: "보안·VPN", svg: '<rect x="5" y="10.5" width="14" height="10" rx="2"/><path d="M8.5 10.5v-3a3.5 3.5 0 0 1 7 0v3"/>'},
    settings: {label: "설정", svg: '<path d="M4 7h10M18 7h2M4 17h4M12 17h8"/><circle cx="16" cy="7" r="2"/><circle cx="10" cy="17" r="2"/>'},
    bolt:     {label: "빠른 실행", svg: '<path d="M13 3 5.5 13.5H12L11 21l7.5-10.5H12z"/>'},
  };
  const colors = {slate: "회색", blue: "파랑", teal: "청록", green: "초록", amber: "호박", rose: "장미"};
  const kindDefault = {program: "window", folder: "folder", script: "terminal"};
  function svg(action, size) {
    const id = icons[action.icon] ? action.icon : kindDefault[action.kind] || "window";
    const element = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    element.setAttribute("viewBox", "0 0 24 24"); element.setAttribute("width", size); element.setAttribute("height", size);
    element.setAttribute("aria-hidden", "true");
    element.innerHTML = '<g fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">' + icons[id].svg + "</g>";
    return element;
  }
  function color(action) { return colors[action.color] ? action.color : ""; }
  return {icons, colors, svg, color};
})();
