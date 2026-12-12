"use strict";
document.addEventListener("DOMContentLoaded", () => {
  const $ = (id) => document.getElementById(id);
  const kindLabels = {program: "프로그램 실행", folder: "폴더 열기", script: "등록한 스크립트 실행"};
  const ADD_PC = "__add";
  const scheduleDialog = $("schedule-dialog");
  const scheduleDays = [...document.querySelectorAll("#schedule-form [name=weekdays]")];
  const scheduleStamp = new Intl.DateTimeFormat("ko-KR", {
    timeZone: "Asia/Seoul", dateStyle: "medium", timeStyle: "short", hourCycle: "h23"
  });
  // The startup preset is shown as "기본" even when the server has none yet; reflecting it creates one.
  const DEFAULT_NAME = "기본";
  let devices = [], activeId = sessionStorage.getItem("active-pc"), selected = new Set(), busy = false;
  let activePreset = "default", previousShape = "", pickerShape = "", loaded = false;
  const csrf = document.querySelector("[name=csrfmiddlewaretoken]").value;
  let noticeTimer;
  function tell(message, error = false) {
    $("notice").textContent = message;
    $("notice").classList.toggle("error", error);
    $("notice").hidden = false;
    // Confirmations clear themselves so the phone layout gets its space back; errors stay until replaced.
    clearTimeout(noticeTimer);
    if (!error) noticeTimer = setTimeout(() => { $("notice").hidden = true; }, 6000);
  }
  function node(tag, text, className) {
    const element = document.createElement(tag);
    if (text !== undefined) element.textContent = text;
    if (className) element.className = className;
    return element;
  }
  function icon(paths, size = 20) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 24 24"); svg.setAttribute("width", size); svg.setAttribute("height", size);
    svg.setAttribute("aria-hidden", "true"); svg.innerHTML = paths;
    return svg;
  }
  async function api(url, payload) {
    const response = await fetch(url, {method: payload === undefined ? "GET" : "POST",
      headers: payload === undefined ? {} : {"Content-Type":"application/json", "X-CSRFToken":csrf},
      body: payload === undefined ? undefined : JSON.stringify(payload), signal: AbortSignal.timeout(12000)});
    if (response.status === 401) {
      tell("로그인이 만료됐습니다. 다시 로그인해 주세요.", true);
      window.location.assign("/login/?next=/");
      throw new Error("로그인이 필요합니다.");
    }
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(body.error || "요청을 처리하지 못했습니다. 잠시 후 다시 시도해 주세요.");
    return body;
  }
  function device() { return devices.find(d => d.id === activeId); }
  function endpoint(action) { return "/api/devices/" + activeId + "/" + action + "/"; }
  function selection() { return device().actions.filter(action => selected.has(action.id)).map(action => action.id); }
  function defaultPreset(d) { return d.presets.find(p => p.id === d.default_preset_id); }
  // Cards in display order: the startup preset first, then the others.
  function cards(d) {
    const startup = defaultPreset(d);
    return [{key: "default", preset: startup, name: DEFAULT_NAME, ids: startup ? startup.action_ids : []},
      ...d.presets.filter(p => p !== startup).map(p => ({key: p.id, preset: p, name: p.name, ids: p.action_ids}))];
  }
  function currentCard(d) { return cards(d).find(c => c.key === activePreset); }
  function sameSet(ids, set) {
    const available = new Set(device().actions.map(a => a.id));
    const usable = ids.filter(id => available.has(id));
    return usable.length === set.size && usable.every(id => set.has(id));
  }
  function update() {
    const d = device(), card = currentCard(d), modified = card && !sameSet(card.ids, selected);
    $("selection-count").textContent = selected.size + " / " + d.actions.length;
    updateWake(d);
    $("modified").hidden = !modified;
    if (!modified) { $("preset-form").hidden = true; $("new-preset-toggle").setAttribute("aria-expanded", "false"); }
    if (card) {
      $("modified-label").textContent = card.name + " 수정됨";
      $("modified-label").title = "켜기는 바뀐 조합을 이번 한 번만 실행합니다. 계속 쓰려면 반영하거나 새로 저장하세요.";
      $("apply-preset").textContent = card.key === "default" ? "기본에 반영" : "‘" + card.name + "’에 반영";
    }
    document.querySelectorAll(".preset-card").forEach(button => {
      const pressed = button.dataset.key === String(activePreset);
      button.setAttribute("aria-pressed", String(pressed));
      button.classList.toggle("is-modified", pressed && modified);
      const meta = button.querySelector(".preset-meta");
      meta.textContent = pressed && modified ? "수정됨" : meta.dataset.base;
    });
    // Keep the chosen card visible in the phone's sideways preset strip without moving the page.
    const strip = $("presets"), chosen = strip.querySelector('[aria-pressed="true"]');
    if (chosen && strip.scrollWidth > strip.clientWidth) {
      const box = strip.getBoundingClientRect(), card = chosen.getBoundingClientRect();
      if (card.left < box.left + 16) strip.scrollLeft -= box.left + 16 - card.left;
      else if (card.right > box.right - 16) strip.scrollLeft += card.right - (box.right - 16);
    }
  }
  function renderTasks(d) {
    const list = $("tasks");
    list.replaceChildren(node("legend", "이번에 실행할 작업", "sr-only"));
    d.actions.forEach(action => {
      const tile = node("label", undefined, "tile");
      tile.title = action.label + " · " + (kindLabels[action.kind] || "");
      const input = document.createElement("input");
      input.type = "checkbox"; input.value = action.id; input.checked = selected.has(action.id);
      input.className = "tile-input";
      input.addEventListener("change", () => {
        input.checked ? selected.add(action.id) : selected.delete(action.id);
        update();
      });
      tile.dataset.color = TaskIcons.color(action);
      const glyph = node("span", undefined, "tile-icon");
      glyph.append(TaskIcons.svg(action, 22));
      const name = node("span", action.label, "tile-name");
      name.append(node("span", " · " + (kindLabels[action.kind] || ""), "sr-only"));
      const check = node("span", undefined, "tile-check");
      check.append(icon('<path d="m6 12.5 4 4 8-9" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>', 12));
      tile.append(input, glyph, name, check); list.append(tile);
    });
    $("no-tasks").hidden = d.actions.length !== 0;
    update();
  }
  function renderPresets(d) {
    const available = new Set(d.actions.map(a => a.id));
    if (!currentCard(d)) activePreset = "default";
    $("presets").replaceChildren(...cards(d).map(card => {
      const button = node("button", undefined, "preset-card"); button.type = "button";
      button.dataset.key = String(card.key);
      const missing = card.ids.some(id => !available.has(id));
      const count = card.ids.filter(id => available.has(id)).length;
      const base = missing ? "PC에서 빠진 작업 있음" : card.key === "default" ?
        (card.preset ? "전원 버튼 · " + count + "개" : "전원 버튼 · 없음") : count + "개 작업";
      const meta = node("span", base, "preset-meta" + (missing ? " warn" : "")); meta.dataset.base = base;
      const check = node("span", undefined, "preset-check");
      check.append(icon('<path d="m6 12.5 4 4 8-9" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>', 12));
      // The pieces this preset holds, as their kind icons: a preset reads as a bundle of task tiles.
      const pieces = node("span", undefined, "preset-pieces");
      const held = d.actions.filter(a => card.ids.includes(a.id));
      held.slice(0, 5).forEach(a => {
        const chip = node("span", undefined, "piece"); chip.dataset.color = TaskIcons.color(a);
        chip.append(TaskIcons.svg(a, 13)); pieces.append(chip);
      });
      if (held.length > 5) pieces.append(node("span", "+" + (held.length - 5), "piece more"));
      button.append(node("span", card.name, "preset-name"), meta, pieces, check);
      if (card.key === "default") button.title = "Windows에 로그인하면 실행하는 작업입니다. 원격 요청이 있으면 그 요청을 먼저 실행합니다.";
      button.addEventListener("click", () => {
        activePreset = card.key; selected = new Set(card.ids.filter(id => available.has(id)));
        renderTasks(d);
      });
      return button;
    }));
  }
  function stamp(iso) {
    const date = new Date(iso), today = new Date().toDateString() === date.toDateString();
    return date.toLocaleString("ko-KR", today ? {hour:"2-digit", minute:"2-digit"} : {month:"numeric", day:"numeric", hour:"2-digit", minute:"2-digit"});
  }
  function renderLive(d) {
    const run = d.runs.find(r => r.status === "pending" || r.status === "running");
    $("live-run").hidden = !run;
    if (!run) return;
    $("live-run").className = "live-run " + run.status;
    const count = run.action_ids.length ? run.action_ids.length + "개 작업" : "작업 없음";
    if (run.status === "pending") {
      $("live-title").textContent = "PC 응답 대기 중";
      $("live-detail").textContent = count + " · " + stamp(run.expires_at) + "까지 응답 없으면 만료";
    } else {
      $("live-title").textContent = "PC에서 작업 실행 중";
      $("live-detail").textContent = count + " · 결과는 최근 실행에 표시";
    }
    $("live-cancel").hidden = run.status !== "pending";
    $("live-cancel").dataset.run = run.id;
  }
  function renderRuns(d) {
    const list = $("runs"); list.replaceChildren();
    if (!d.runs.length) list.append(node("p", "아직 실행 기록이 없습니다.", "empty-message"));
    d.runs.slice(0, 6).forEach(run => {
      const row = node("article", undefined, "run"), header = node("div", undefined, "run-header");
      const time = node("time", stamp(run.created_at)); time.dateTime = run.created_at;
      header.append(node("span", run.status_label, "run-state " + run.status), time);
      row.append(header, node("p", (run.source === "default" ? "전원 버튼 · 기본" : "원격 요청") + " · " + run.action_ids.length + "개 작업", "run-source"));
      if (run.results.length) {
        const details = document.createElement("details"); details.append(node("summary", "작업별 결과"));
        run.results.forEach(result => {
          const action = d.actions.find(a => a.id === result.id);
          details.append(node("p", (action ? action.label : result.id) + " — " + result.message, "run-result"));
        });
        row.append(details);
      }
      list.append(row);
    });
    renderLive(d);
    updateWake(d);
  }
  function updateWake(d) {
    const running = d.runs.some(r => r.status === "running");
    $("wake-label").textContent = d.agent_online ? "작업 켜기" : "PC 켜기";
    $("wake").disabled = busy || running || (d.agent_online && !selected.size);
    $("wake").title = running ? "실행 중인 작업의 결과를 기다려 주세요."
      : d.agent_online && !selected.size ? "실행할 작업을 선택해 주세요." : "";
  }
  function renderPicker() {
    const picker = $("pc-select"), shape = JSON.stringify([activeId, devices.map(d => [d.id, d.name])]);
    if (shape === pickerShape) return;
    pickerShape = shape;
    picker.replaceChildren(...devices.map(d => { const o = node("option", d.name); o.value = d.id; return o; }));
    const separator = node("option", "──────────"); separator.disabled = true;
    const add = node("option", "+ PC 연결 추가"); add.value = ADD_PC;
    picker.append(separator, add);
    picker.value = activeId || "";
    // Size the native select to the current name so the chevron sits right after it.
    const probe = node("span", device() ? device().name : "", "pc-probe");
    probe.style.cssText = "position:absolute;visibility:hidden;white-space:pre;font:inherit;font-weight:600";
    picker.parentElement.append(probe);
    picker.style.width = Math.ceil(probe.getBoundingClientRect().width + 34) + "px";
    probe.remove();
  }
  function renderScheduleResult(d) {
    const last = d.wake_schedule?.last_occurrence;
    $("schedule-result").textContent = last
      ? scheduleStamp.format(new Date(last.scheduled_for)) + " 예약 · " + last.status_label
        + ". PC 응답은 시작 화면에서 확인할 수 있습니다."
      : "아직 예약 송신 기록이 없습니다.";
  }
  function render(rebuild = false) {
    const d = device();
    $("empty-state").hidden = Boolean(d); $("workspace").hidden = !d; $("history").hidden = !d;
    document.body.classList.toggle("has-device", Boolean(d));
    ["pc-picker", "agent-state", "refresh", "history-open", "schedule-open"].forEach(id => { $(id).hidden = !d; });
    $("pc-heading-empty").hidden = Boolean(d);
    if (!d) { $("add-device").open = true; return; }
    renderPicker();
    $("agent-state").textContent = d.agent_online ? "PC 에이전트 응답 중" : "최근 PC 응답 없음";
    $("agent-state").title = d.agent_online ? "" : "최근 45초 안에 에이전트 응답이 없었습니다. 전원이 꺼졌다는 뜻은 아닙니다.";
    $("agent-state").classList.toggle("online", d.agent_online);
    const shape = JSON.stringify([d.id,d.actions,d.presets,d.default_preset_id]);
    if (rebuild || shape !== previousShape) {
      selected = new Set([...selected].filter(id => d.actions.some(a => a.id === id)));
      renderPresets(d); renderTasks(d); previousShape = shape;
    }
    renderRuns(d);
    if (scheduleDialog.open) renderScheduleResult(d);
  }
  function startFromDefault() {
    const d = device(); if (!d) return;
    const preset = defaultPreset(d);
    activePreset = "default"; selected = new Set(preset?.action_ids || []);
  }
  async function refresh() {
    const response = await api("/api/state/");
    devices = response.devices;
    if (!devices.some(d => d.id === activeId)) activeId = devices[0]?.id;
    if (!loaded && device()) { startFromDefault(); loaded = true; }
    render();
  }
  async function perform(action, report = tell) {
    if (busy) return;
    busy = true;
    const controls = [...document.querySelectorAll("button, #pc-select, #schedule-form input")];
    const disabled = controls.map(control => control.disabled);
    controls.forEach(control => control.disabled = true);
    $("main").setAttribute("aria-busy", "true");
    try { await action(); } catch (error) {
      const timeout = report === tell
        ? "응답 시간이 길어지고 있습니다. 최근 실행 기록을 확인한 뒤 다시 시도해 주세요."
        : "응답 시간이 길어지고 있습니다. 창을 다시 열어 저장 여부를 확인해 주세요.";
      report(error.name === "TimeoutError" ? timeout : error.message, true);
    }
    finally {
      busy = false; controls.forEach((control,i) => { if (control.isConnected) control.disabled = disabled[i]; });
      $("main").removeAttribute("aria-busy");
      if (device()) renderRuns(device());
    }
  }
  $("pc-select").addEventListener("change", () => {
    const value = $("pc-select").value;
    if (busy || value === ADD_PC) {
      $("pc-select").value = activeId;
      if (value === ADD_PC) { $("add-device").open = true; $("add-device").scrollIntoView({block:"start"}); $("pc-name").focus({preventScroll:true}); }
      return;
    }
    activeId = value; sessionStorage.setItem("active-pc", activeId);
    startFromDefault(); previousShape = ""; render(true);
  });
  $("wake").addEventListener("click", () => perform(async () => {
    const response = await api(endpoint("wake"), {action_ids:selection(), task_only:device().agent_online});
    tell(response.preview ? "모의 요청을 저장했습니다. 실제 PC에는 패킷을 보내지 않았습니다." : response.packet_sent
      ? "PC를 깨우는 요청을 보냈습니다." : "선택한 작업을 실행하도록 요청했습니다.");
    await refresh();
  }));
  function tellSchedule(message, error = false) {
    const notice = $("schedule-notice");
    notice.hidden = false;
    notice.textContent = message;
    notice.classList.toggle("error", error);
  }
  $("schedule-open").addEventListener("click", () => {
    const d = device();
    const saved = d.wake_schedule;
    $("schedule-pc").textContent = d.name;
    const weekdays = saved?.weekdays ?? [0, 1, 2, 3, 4];
    scheduleDays.forEach(input => { input.checked = weekdays.includes(Number(input.value)); });
    $("schedule-time").value = saved?.local_time ?? "07:00";
    $("schedule-enabled").checked = saved?.enabled ?? false;
    $("schedule-notice").hidden = true;
    renderScheduleResult(d);
    $("menu").open = false;
    scheduleDialog.showModal();
  });
  $("schedule-close").addEventListener("click", () => scheduleDialog.close());
  scheduleDialog.addEventListener("cancel", event => { if (busy) event.preventDefault(); });
  scheduleDialog.addEventListener("close", () => $("menu").querySelector("summary").focus());
  $("schedule-form").addEventListener("submit", event => {
    event.preventDefault();
    perform(async () => {
      const weekdays = scheduleDays.filter(input => input.checked).map(input => Number(input.value));
      const d = device();
      d.wake_schedule = await api(endpoint("wake-schedule"), {
        weekdays, local_time: $("schedule-time").value, enabled: $("schedule-enabled").checked
      });
      renderScheduleResult(d);
      tellSchedule(d.wake_schedule.enabled ? "켜기 예약을 저장했습니다." : "켜기 예약을 껐습니다.");
    }, tellSchedule);
  });
  $("live-cancel").addEventListener("click", () => perform(async () => {
    await api(endpoint("runs/" + $("live-cancel").dataset.run + "/cancel"), {});
    tell("대기 요청을 취소했습니다."); await refresh();
  }));
  $("select-all").addEventListener("click", () => { selected = new Set(device().actions.map(a => a.id)); renderTasks(device()); });
  $("clear-selection").addEventListener("click", () => { selected.clear(); renderTasks(device()); });
  $("apply-preset").addEventListener("click", () => perform(async () => {
    const card = currentCard(device());
    const saved = await api(endpoint("presets"), {name: card.preset ? card.preset.name : DEFAULT_NAME, action_ids: selection()});
    if (card.key === "default" && !card.preset) await api(endpoint("default"), {preset_id: saved.id});
    tell(card.key === "default" ? "기본에 반영했습니다. 전원 버튼으로 켜고 로그인하면 이 작업을 실행합니다." : "‘" + card.name + "’ 프리셋에 반영했습니다.");
    await refresh();
  }));
  $("new-preset-toggle").addEventListener("click", () => {
    const open = $("preset-form").hidden;
    $("preset-form").hidden = !open; $("new-preset-toggle").setAttribute("aria-expanded", String(open));
    if (open) $("preset-name").focus();
  });
  $("preset-form").addEventListener("submit", event => {
    event.preventDefault();
    perform(async () => {
      const saved = await api(endpoint("presets"), {name:$("preset-name").value, action_ids:selection()});
      activePreset = saved.id === device().default_preset_id ? "default" : saved.id;
      tell("‘" + saved.name + "’ 프리셋을 저장했습니다."); $("preset-name").value = ""; await refresh();
    });
  });
  $("device-form").addEventListener("submit", event => {
    event.preventDefault();
    perform(async () => {
      const fields = Object.fromEntries(new FormData(event.target));
      fields.port = Number(fields.port);
      const response = await api("/api/devices/", fields);
      const file = new Blob([JSON.stringify({...response.config,server_url:window.location.origin}, null, 2)], {type:"application/json"});
      const link = document.createElement("a"), url = URL.createObjectURL(file);
      link.href = url; link.download = "agent.json"; document.body.append(link); link.click(); link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      activeId = response.config.device_id; sessionStorage.setItem("active-pc", activeId);
      tell("PC를 등록했습니다. 내려받은 agent.json을 해당 PC의 에이전트 폴더에 보관해 주세요.");
      event.target.reset(); $("add-device").open = false;
      await refresh(); startFromDefault(); render(true);
    });
  });
  $("refresh").addEventListener("click", () => perform(refresh));
  // On phones the history and the add-PC form open as full-screen panels over the task screen.
  function showHistory(open) {
    document.body.classList.toggle("show-history", open);
    $("history-open").setAttribute("aria-expanded", String(open));
    (open ? $("history-close") : $("history-open")).focus({preventScroll:true});
  }
  $("history-open").addEventListener("click", () => showHistory(true));
  $("history-close").addEventListener("click", () => showHistory(false));
  $("add-close").addEventListener("click", () => { $("add-device").open = false; $("pc-select").focus({preventScroll:true}); });
  document.addEventListener("click", event => { if (!$("menu").contains(event.target)) $("menu").open = false; });
  document.addEventListener("keydown", event => {
    if (event.key !== "Escape" || scheduleDialog.open) return;
    if ($("menu").open) { $("menu").open = false; $("menu").querySelector("summary").focus(); return; }
    if (document.body.classList.contains("show-history")) showHistory(false);
    else if ($("add-device").open && device()) { $("add-device").open = false; $("pc-select").focus({preventScroll:true}); }
  });
  refresh().catch(error => tell(error.message, true));
  async function poll() {
    if (!document.hidden && !busy) {
      try { await refresh(); } catch (error) { tell("서버에 연결하지 못했습니다. 연결을 확인한 뒤 새로고침해 주세요.", true); }
    }
    window.setTimeout(poll, 5000);
  }
  window.setTimeout(poll, 5000);
});
