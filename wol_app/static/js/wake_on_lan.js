"use strict";
document.addEventListener("DOMContentLoaded", () => {
  const $ = (id) => document.getElementById(id);
  const kindLabels = {program: "프로그램 실행", folder: "폴더 열기", script: "등록한 스크립트 실행"};
  let devices = [], activeId = sessionStorage.getItem("active-pc"), selected = new Set(), busy = false;
  let previousShape = "", loaded = false;
  const csrf = document.querySelector("[name=csrfmiddlewaretoken]").value;
  function tell(message, error = false) {
    $("notice").textContent = message;
    $("notice").classList.toggle("error", error);
    $("notice").hidden = false;
  }
  function node(tag, text, className) {
    const element = document.createElement(tag);
    if (text !== undefined) element.textContent = text;
    if (className) element.className = className;
    return element;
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
  function count() {
    $("selection-count").textContent = selected.size + "개 선택";
    $("launch-summary").textContent = selected.size ? selected.size + "개 작업을 한 번에 준비합니다." : "작업 실행 없이 PC만 켭니다.";
  }
  function option(value, text) {
    const item = node("option", text); item.value = value === null ? "" : value; return item;
  }
  function renderTasks(d) {
    const list = $("tasks");
    list.replaceChildren(node("legend", "PC에 등록된 작업", "sr-only"));
    d.actions.forEach(action => {
      const row = node("label", undefined, "task-row");
      const input = document.createElement("input");
      input.type = "checkbox"; input.value = action.id; input.checked = selected.has(action.id);
      input.addEventListener("change", () => {
        input.checked ? selected.add(action.id) : selected.delete(action.id);
        $("preset-select").value = ""; count();
      });
      const copy = node("span", undefined, "task-copy");
      copy.append(node("span", action.label, "task-name"), node("span", kindLabels[action.kind], "task-kind"));
      row.append(input, copy); list.append(row);
    });
    $("no-tasks").hidden = d.actions.length !== 0;
    count();
  }
  function renderPresets(d) {
    $("preset-select").replaceChildren(option("", "직접 선택"));
    $("default-select").replaceChildren(option("", "기본 작업 없음"));
    d.presets.forEach(p => {
      $("preset-select").append(option(p.id, p.name));
      $("default-select").append(option(p.id, p.name));
    });
    $("default-select").value = d.default_preset_id || "";
    const preset = d.presets.find(p => p.id === d.default_preset_id);
    const available = new Set(d.actions.map(a => a.id));
    const missing = preset && preset.action_ids.some(id => !available.has(id));
    $("default-summary").textContent = missing ? "기본 프리셋에 PC에서 제거된 작업이 있습니다. 구성을 다시 저장해 주세요." :
      preset ? preset.action_ids.length + "개 작업 · 원격 요청이 있으면 그 요청을 먼저 실행합니다." : "평소처럼 켜면 추가 작업을 실행하지 않습니다.";
  }
  function renderRuns(d) {
    const list = $("runs"); list.replaceChildren();
    if (!d.runs.length) { list.append(node("p", "아직 실행 기록이 없습니다.", "empty-message")); return; }
    d.runs.slice(0, 5).forEach(run => {
      const row = node("article", undefined, "run"), header = node("div", undefined, "run-header");
      const stamp = node("time", new Date(run.created_at).toLocaleTimeString("ko-KR", {hour:"2-digit",minute:"2-digit"}));
      stamp.dateTime = run.created_at;
      header.append(node("span", run.status_label, "run-state " + run.status), stamp);
      row.append(header, node("p", (run.source === "default" ? "기본 프리셋" : "모바일 선택") + " · " + run.action_ids.length + "개 작업", "run-source"));
      if (run.results.length) {
        const details = document.createElement("details"); details.append(node("summary", "작업별 결과"));
        run.results.forEach(result => {
          const action = d.actions.find(a => a.id === result.id);
          details.append(node("p", (action ? action.label : result.id) + " — " + result.message, "run-result"));
        });
        row.append(details);
      }
      if (run.status === "pending") {
        const cancel = node("button", "대기 요청 취소", "text-button"); cancel.type = "button";
        cancel.addEventListener("click", () => perform(async () => {
          await api(endpoint("runs/" + run.id + "/cancel"), {});
          tell("대기 요청을 취소했습니다."); await refresh();
        }));
        row.append(cancel);
      }
      list.append(row);
    });
    $("wake").disabled = busy || d.runs.some(r => r.status === "running");
    $("wake").title = d.runs.some(r => r.status === "running") ? "실행 중인 작업의 결과를 기다려 주세요." : "";
  }
  function render(rebuild = false) {
    const list = $("device-list"); list.replaceChildren();
    devices.forEach(d => {
      const button = node("button", undefined, "device-button"); button.type = "button";
      button.setAttribute("aria-pressed", String(d.id === activeId));
      button.append(node("span", "", "device-dot"), node("span", d.name, "device-label"));
      button.addEventListener("click", () => {
        if (busy) return;
        activeId = d.id; sessionStorage.setItem("active-pc", activeId);
        selected = new Set(); previousShape = ""; render(true);
      });
      list.append(button);
    });
    const d = device();
    $("empty-state").hidden = Boolean(d); $("workspace").hidden = !d;
    if (!d) { list.append(node("p", "등록한 PC가 없습니다.", "muted")); return; }
    $("device-name").textContent = d.name;
    $("agent-state").textContent = d.agent_online ? "PC 에이전트 응답 중" : "최근 PC 응답 없음";
    $("agent-state").classList.toggle("online", d.agent_online);
    const shape = JSON.stringify([d.id,d.actions,d.presets,d.default_preset_id]);
    if (rebuild || shape !== previousShape) {
      selected = new Set([...selected].filter(id => d.actions.some(a => a.id === id)));
      renderTasks(d); renderPresets(d); previousShape = shape;
    }
    renderRuns(d);
  }
  async function refresh() {
    const response = await api("/api/state/");
    devices = response.devices;
    if (!devices.some(d => d.id === activeId)) activeId = devices[0]?.id;
    if (!loaded && device()) {
      const preset = device().presets.find(p => p.id === device().default_preset_id);
      selected = new Set(preset?.action_ids || []); loaded = true;
    }
    render();
  }
  async function perform(action) {
    if (busy) return;
    busy = true;
    const buttons = [...document.querySelectorAll("button")];
    const disabled = buttons.map(button => button.disabled);
    buttons.forEach(button => button.disabled = true);
    $("main").setAttribute("aria-busy", "true");
    try { await action(); } catch (error) { tell(error.name === "TimeoutError" ? "응답 시간이 길어지고 있습니다. 최근 실행 기록을 확인한 뒤 다시 시도해 주세요." : error.message, true); }
    finally {
      busy = false; buttons.forEach((button,i) => button.disabled = disabled[i]);
      $("main").removeAttribute("aria-busy");
      if (device()) renderRuns(device());
    }
  }
  $("wake").addEventListener("click", () => perform(async () => {
    const response = await api(endpoint("wake"), {action_ids:selection()});
    tell(response.preview ? "모의 요청을 저장했습니다. 실제 PC에는 패킷을 보내지 않았습니다." : "켜기 요청을 보냈습니다. PC가 응답하면 선택한 작업을 실행합니다.");
    await refresh();
  }));
  $("preset-select").addEventListener("change", () => {
    const preset = device().presets.find(p => String(p.id) === $("preset-select").value);
    selected = new Set(preset ? preset.action_ids : []); renderTasks(device());
  });
  $("select-all").addEventListener("click", () => { selected = new Set(device().actions.map(a => a.id)); $("preset-select").value = ""; renderTasks(device()); });
  $("clear-selection").addEventListener("click", () => { selected.clear(); $("preset-select").value = ""; renderTasks(device()); });
  $("preset-form").addEventListener("submit", event => {
    event.preventDefault();
    perform(async () => {
      await api(endpoint("presets"), {name:$("preset-name").value, action_ids:selection()});
      tell("프리셋을 저장했습니다."); $("preset-name").value = ""; await refresh();
    });
  });
  $("set-default").addEventListener("click", () => perform(async () => {
    await api(endpoint("default"), {preset_id:$("default-select").value ? Number($("default-select").value) : null});
    tell("기본 프리셋을 적용했습니다."); await refresh();
  }));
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
      activeId = response.config.device_id;
      tell("PC를 등록했습니다. 내려받은 agent.json을 해당 PC의 에이전트 폴더에 보관해 주세요.");
      event.target.reset(); $("add-device").open = false; await refresh();
    });
  });
  $("refresh").addEventListener("click", () => perform(refresh));
  refresh().catch(error => tell(error.message, true));
  async function poll() {
    if (!document.hidden && !busy) {
      try { await refresh(); } catch (error) { tell("서버에 연결하지 못했습니다. 연결을 확인한 뒤 새로고침해 주세요.", true); }
    }
    window.setTimeout(poll, 5000);
  }
  window.setTimeout(poll, 5000);
});
