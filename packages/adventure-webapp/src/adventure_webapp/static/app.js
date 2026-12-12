// Adventure SPA -- single-scene loop: select -> roll -> narrate
const $ = (id) => document.getElementById(id);
let gameId = null;
let autoTimer = null;
let templates = [];
let lastGame = null;
let storyView = "story"; // story | lonelog | raw
let debugView = "state"; // state | lonelog

async function fetchJSON(url, opts) {
  const res = await fetch(url, {headers: {"Content-Type":"application/json"}, ...opts});
  const text = await res.text();
  let data = null;
  try { data = text ? JSON.parse(text) : null; } catch { data = {raw:text}; }
  if (!res.ok) {
    const detail = data && data.detail;
    const message = Array.isArray(detail) ? detail.map(item=>item.msg || "Invalid input").join("; ") : detail;
    throw new Error(message || res.statusText);
  }
  return data;
}

function esc(s){ return String(s??"").replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;"); }

function outcomePill(outcome){
  const cls = outcome==="success"?"success": outcome==="critical"?"critical": outcome==="partial"?"partial": outcome==="failure"?"failure":"";
  return `<span class="pill ${cls}">${esc(outcome||"")}</span>`;
}

async function loadTemplates(){
  const data = await fetchJSON("/api/templates");
  templates = data;
  const sel = $("template");
  sel.innerHTML = data.map(t=>`<option value="${t.template_id}">${t.title} — ${t.objective.slice(0,54)}</option>`).join("");
  sel.addEventListener("change", renderTemplateMeta);
  renderTemplateMeta();
}
function renderTemplateMeta(){
  const tid = $("template").value;
  const t = templates.find(x=>x.template_id===tid);
  if(!t) return;
  if(tid === "goblin-gangsters") $("oracle-mode").value = "tce";
  $("oracle-mode").disabled = tid === "goblin-gangsters";
  $("template-meta").textContent = `${t.location||""} · ${t.threat||""} · ${t.segments} segments · ${t.beats.length} beats`;
  $("template-desc").textContent = `${t.objective} — beats: ${t.beats.join(" → ")}`;
}

async function startScene(){
  const template_id = $("template").value;
  const actor = $("actor").value.trim() || "Elaria";
  const oracle_mode = $("oracle-mode").value;
  const seed = $("seed").value ? parseInt($("seed").value,10) : null;
  const btn = $("btn-start");
  btn.disabled = true; btn.textContent = "Starting...";
  try {
    const data = await fetchJSON("/api/games", {method:"POST", body: JSON.stringify({template_id, actor, seed, oracle_mode})});
    gameId = data.game_id;
    lastGame = data;
    $("game-id").textContent = gameId;
    $("play").style.display = "";
    $("story-sec").style.display = "";
    $("btn-restart").style.display = "";
    $("setup-pill").textContent = data.scene.title;
    $("scene-title").textContent = data.scene.title;
    $("scene-objective").textContent = data.scene.objective;
    renderGame(data);
  } catch(e){
    alert("Start failed: "+e.message);
  } finally { btn.disabled=false; btn.textContent="Start scene"; }
}

function renderKnownFeatures(features){
  if(!Array.isArray(features) || !features.length) return "";
  return `<div class="small muted">Known: ${features.map(f=>`${esc(f.name)} (${esc(f.status)})`).join(" · ")}</div>`;
}

function renderCampaign(record, kind){
  const resultLabels = {completed:"Mission completed", escaped:"Escaped", eliminated:"The hero was eliminated", overcome_in_combat:"The hero was overcome in combat", dead_in_escape:"The hero died during the escape", turn_limit:"Turn limit reached", combat_round_limit:"Combat round limit reached"};
  const rows = [];
  if(kind === "goblin-gangsters"){
    const assignment = record.assignment || {};
    rows.push(`<div class="turn"><b>Assignment:</b> ${esc(assignment.objective)} · ${esc(assignment.location)} · ${esc(assignment.complication)}</div>`);
    (record.turns || []).forEach(turn=>{
      const description = (turn.descriptions || {})[turn.picked] || turn.command;
      const roll = turn.roll || {};
      const effect = turn.narrative_effect;
      rows.push(`<div class="turn"><div class="small muted">${esc(turn.stage)}</div>${renderKnownFeatures(turn.known_features)}<div>${esc(description)}</div><div class="small">${esc(roll.critical_failure ? "critical failure" : roll.successes > 1 ? "exceptional success" : turn.outcome)} · dice ${esc((roll.dice || []).join(", "))}${roll.resolve_lost ? ` · resolve lost ${esc(roll.resolve_lost)}` : ""}</div>${turn.response_text ? `<div>${esc(turn.response_text)}</div>` : ""}${effect ? `<div class="small">${esc(effect.type)}: ${esc(effect.name)}</div>` : ""}</div>`);
    });
    if(record.twist){
      rows.push(`<div class="turn">Twist dice: ${esc((record.twist.faces || []).join(", "))}.${record.twist.prompt ? ` ${esc(record.twist.prompt)}` : ""}</div>`);
    }
  } else {
    (record.events || []).forEach(event=>{
      if(event.type === "incident"){
        const t = event.tables || {};
        rows.push(`<div class="turn"><b>Incident ${esc(event.scene)}:</b> ${esc((t.situation || {}).value)} · ${esc((t.location || {}).value)} · ${esc((t.complication || {}).value)}${renderKnownFeatures(event.known_features)}${(event.active_complications || []).length ? `<div class="small muted">Unresolved complications: ${event.active_complications.map(c=>esc(c.name)).join(" · ")}</div>` : ""}</div>`);
      } else if(event.type === "encounter"){
        rows.push(`<div class="turn">${esc(event.description)}</div>`);
      } else if(event.type === "response_offer"){
        rows.push(`<div class="turn">${esc(event.description)}<div class="small muted">Difficulty ${esc(event.base_difficulty)} · ${event.dangerous ? "dangerous" : "not dangerous"}</div></div>`);
      } else if(event.type === "return"){
        rows.push(`<div class="turn">The hero returns with ${esc(event.resolve)} resolve.</div>`);
      } else if(event.type === "challenge"){
        const outcome = event.critical_failure ? "critical failure" : event.successes > 1 ? "exceptional success" : event.successes ? "success" : "failure";
        rows.push(`<div class="turn"><b>${esc(event.name)}</b> · ${esc(outcome)} · dice ${esc((event.dice || []).join(", "))}${event.resolve_lost ? ` · resolve lost ${esc(event.resolve_lost)}` : ""}<div>${esc(event.outcome_text)}</div>${renderKnownFeatures(event.known_features)}${event.narrative_effect ? `<div class="small">${esc(event.narrative_effect.type)}: ${esc(event.narrative_effect.name)}</div>` : ""}</div>`);
      } else if(event.type === "epilogue"){
        rows.push(`<div class="turn">${event.truck_keys ? "The survivor finds the truck keys." : "The hero did not escape."} Horde effort remaining: ${esc(event.horde_effort)}. Twist dice: ${esc((event.twist_faces || []).join(", "))}.${event.twist_prompt ? ` ${esc(event.twist_prompt)}` : ""}${renderKnownFeatures(event.known_features)}</div>`);
      }
    });
  }
  $("campaign-result").innerHTML = `<h3>${esc(resultLabels[record.result] || record.result)}</h3>${rows.join("")}`;
}

async function loadCampaignMethods(){
  try {
    const groups = await fetchJSON("/api/campaigns/goblin-gangsters/methods");
    const methods = [...new Set(Object.values(groups).flat())];
    for(const id of ["campaign-matching", "campaign-outside", "campaign-dangerous"]){
      const select = $(id);
      select.innerHTML = "";
      methods.forEach(method=>{
        const option = document.createElement("option");
        option.value = method;
        option.textContent = method.replaceAll("_", " ");
        select.appendChild(option);
      });
    }
    $("campaign-method-error").textContent = "";
  } catch(error) {
    $("campaign-method-error").textContent = `Could not load action rulings: ${error.message}`;
  }
}

async function loadWinterChallenges(){
  try {
    const challenges = await fetchJSON("/api/campaigns/dead-of-winter/challenges");
    const select = $("winter-outside");
    select.innerHTML = "";
    challenges.forEach(name=>{
      const option = document.createElement("option");
      option.value = name;
      option.textContent = name;
      select.appendChild(option);
    });
    $("winter-challenge-error").textContent = "";
  } catch(error) {
    $("winter-challenge-error").textContent = `Could not load challenges: ${error.message}`;
  }
}

async function runCampaign(){
  const kind = $("campaign-kind").value;
  const seedText = $("campaign-seed").value;
  const seed = seedText === "" ? 42 : Number(seedText);
  const name = $("campaign-name").value.trim();
  const character = {trait: $("campaign-trait").value};
  if(name) character.name = name;
  if(kind === "dead-of-winter") character.style = $("campaign-style").value;
  const options = {address_complications: $("campaign-complications").checked, spend_benefits: $("campaign-benefits").checked};
  if(kind === "dead-of-winter"){
    options.outside_challenges = Array.from($("winter-outside").selectedOptions, option=>option.value);
  }
  if(kind === "goblin-gangsters"){
    const selected = id => Array.from($(id).selectedOptions, option=>option.value);
    options.difficulty = Number($("campaign-difficulty").value);
    options.matching_methods = selected("campaign-matching");
    options.outside_concept = selected("campaign-outside");
    options.dangerous_methods = selected("campaign-dangerous");
  }
  const file = $("campaign-flavor").files[0];
  const button = $("btn-campaign");
  $("campaign-error").textContent = "";
  $("campaign-result").innerHTML = "";
  button.disabled = true;
  button.textContent = "Running…";
  try {
    if(!Number.isSafeInteger(seed)) throw new Error("Enter a whole-number seed.");
    const body = {seed, character, options};
    if(file) body.flavor = JSON.parse(await file.text());
    const result = await fetchJSON(`/api/campaigns/${kind}/auto`, {method:"POST", body:JSON.stringify(body)});
    renderCampaign(result, kind);
  } catch(error) {
    $("campaign-error").textContent = `Could not run the campaign: ${error.message}`;
  } finally {
    button.disabled = false;
    button.textContent = "Run campaign";
  }
}

function renderGame(g){
  lastGame = g;
  const clock = g.clock || {ticks:0, segments:6, completed:false};
  const pct = clock.segments ? Math.round(100*clock.ticks/clock.segments) : 0;
  $("clock-fill").style.width = pct+"%";
  $("clock-label").textContent = `${clock.name||"progress"} ${clock.ticks}/${clock.segments}`;
  $("clock-pill").textContent = `${clock.ticks}/${clock.segments}${clock.completed?" ✓":""}`;
  $("status-pill").textContent = g.completed ? "resolved" : "active";
  $("status-pill").className = "pill " + (g.completed ? "accent" : "");
  $("story-pill").textContent = `${g.turns.length} turns${g.completed?" · completed":""}`;
  renderTurnArea(g);
  renderStorySection(g);
  renderDebug(g);
  if(g.completed){
    stopAuto();
    $("turn-area").insertAdjacentHTML("beforeend", `<div class="empty" style="margin-top:12px">${g.result === "defeated" ? "You were overcome; the encounter ended in defeat." : "Scene resolved."} The story is below. Toggle choices/rolls or start a new scene.</div>`);
  } else if($("auto").checked){
    scheduleAuto();
  }
}

function renderTurnArea(g){
  const pending = g.pending;
  const box = $("turn-area");
  if(g.completed){
    box.innerHTML = `<div class="turn done"><div class="small muted">All beats played — clock completed.</div></div>`;
    return;
  }
  if(!pending){
    box.innerHTML = `<div class="empty">No pending turn — advancing...</div>`;
    return;
  }
  const choices = pending.choices||{};
  const showRolls = $("show-rolls").checked;
  const features = Array.isArray(pending.known_features) ? pending.known_features : [];
  const featureContext = features.length
    ? `<div class="small" style="margin:8px 0"><b>Known features:</b> ${features.map(f=>`${esc(f.name)} (${esc(f.status)})`).join(" · ")}</div>`
    : "";
  // Build 3 cards
  const cards = ["obvious","option","odd"].map(cat=>{
    const txt = choices[cat]||"";
    const label = cat;
    const description = (pending.choice_descriptions||{})[cat];
    return `<div class="choice-card" data-pick="${cat}" onclick="pick('${cat}')">
      <div class="label">${esc(label)} <span class="pill" style="float:right">pick</span></div>
      <div>${esc(description || txt)}</div>
      ${description ? `<div class="small muted">${esc(txt)}</div>` : ""}
      <div class="small muted" style="margin-top:6px">${esc(pending.position)}/${esc(pending.effect)}</div>
    </div>`;
  }).join("");
  box.innerHTML = `
    <div class="turn pending">
      <div class="small muted">Beat ${pending.beat_idx+1}: ${esc(pending.beat_title)} · seq ${pending.seq}</div>
      <div style="font-weight:700;margin:4px 0">${esc(pending.situation)}</div>
      ${featureContext}
      <div class="choice-grid">${cards}</div>
      <div class="small muted">${lastGame && lastGame.clock && lastGame.clock.kind === "effort" ? "Pick an action. Roll two dice; each success removes one enemy effort. Failure costs resolve." : "Pick an action to roll for the outcome."} ${showRolls?"Outcome and progress appear in Story.":""}</div>
      <div class="controls" style="margin-top:10px">
        <button class="ghost" onclick="autoOnce()">Auto pick via Triple-O 1d6</button>
        <span class="small muted">Auto distribution: 4-6 obvious, 2-3 option, 1 odd.</span>
      </div>
    </div>
  `;
}

function renderStory(g){
  const showOffered = $("toggle-choices").checked;
  const showChosen = $("toggle-chosen").checked;
  const showOutcome = $("toggle-rolls").checked;
  const hideNonChosen = document.body.dataset.hideNonChosen === "1";
  const container = $("story");
  if(!g.turns.length){
    container.innerHTML = `<span class="muted">Story will appear beat by beat — choices are offered then the die resolves them.</span>`;
    $("timeline").innerHTML = "";
    return;
  }
  // Main story prose
  let html = "";
  g.turns.forEach(t=>{
    if(!t.narration && !t.picked) return; // pending not yet played
    const outcome = t.roll ? t.roll.outcome : null;
    const ticks = t.roll ? t.roll.ticks : null;
    const rolls = t.roll ? (t.roll.rolls||[]) : [];
    const cons = t.roll ? (t.roll.consequence||[]) : [];
    html += `<div style="margin:8px 0;padding:8px 10px;border:1px solid var(--border);border-radius:8px;background:#fff">`;
    html += `<div class="small muted">Beat ${t.beat_idx+1} · ${esc(t.beat_title)} ${t.roll ? outcomePill(outcome) : ""} ${ticks!=null?`<span class="pill">ticks ${ticks} [${rolls.join(",")}]</span>`:""}</div>`;
    if(t.narration) html += `<div style="margin:6px 0">${esc(t.narration)}</div>`;
    if(showOffered){
      html += `<div class="choice-grid" style="margin-top:8px">`;
      ["obvious","option","odd"].forEach(cat=>{
        if(hideNonChosen && t.picked && cat!==t.picked) return;
        const txt = (t.choices||{})[cat]||"";
        const isChosen = t.picked===cat;
        const cls = "choice-card " + (isChosen && showChosen ? "chosen" : isChosen ? "" : "dim");
        const badge = isChosen ? ` <span class="pill chosen">chosen</span>` : "";
        html += `<div class="${cls}" style="cursor:default"><div class="label">${esc(cat)}${badge}</div><div class="small">${esc(txt)}</div></div>`;
      });
      html += `</div>`;
    } else if(t.picked){
      html += `<div class="small" style="margin-top:6px"><span class="pill chosen">${esc(t.picked)} chosen</span> ${esc((t.choice_descriptions||{})[t.picked] || t.pick_text || "")}</div>`;
    }
    if(showOutcome && t.roll){
      const consTxt = cons.length ? ` — ${esc(cons.slice(0,2).join("; "))}` : "";
      html += `<div class="small muted" style="margin-top:6px">Roll: ${outcomePill(outcome)} rolls [${rolls.join(", ")}] pool ${t.roll.pool} ${esc(t.roll.position)}/${esc(t.roll.effect)} ticks ${ticks}${consTxt}</div>`;
    }
    html += `</div>`;
  });
  container.innerHTML = html || `<span class="muted">—</span>`;

  // Compact timeline below story
  const tl = $("timeline");
  tl.innerHTML = `<div class="small muted">Timeline — every beat played so far.</div>` + g.turns.map(t=>{
    const isPending = !t.picked;
    return `<div class="turn ${isPending?"pending":"done"}" style="padding:8px 10px">
      <div class="small muted">#${t.seq} · ${esc(t.beat_title)} ${isPending?'<span class="pill">pending</span>': outcomePill(t.roll? t.roll.outcome:"")}</div>
      ${t.picked? `<div class="small"><b>Picked ${esc(t.picked)}:</b> ${esc((t.choice_descriptions||{})[t.picked] || t.pick_text || "")} ${t.roll?`→ ${esc(t.roll.outcome)}`:""}</div>` : `<div class="small muted">Awaiting pick…</div>`}
      ${t.narration? `<div class="small" style="margin-top:4px">${esc(t.narration.slice(0,180))}</div>`:""}
    </div>`;
  }).join("");
}

function lonelogLines(g){
  if(Array.isArray(g.lonelog_lines)) return g.lonelog_lines;
  const raw = String(g.lonelog || "");
  // strip ```lonelog fences when backend only sends the markdown block
  const m = raw.match(/```lonelog\s*([\s\S]*?)\s*```/);
  const body = m ? m[1] : raw;
  return body.split("\n").filter((l,i,arr)=>!(i===arr.length-1 && l===""));
}

function lonelogRawText(g){
  return lonelogLines(g).join("\n");
}

function lonelogClass(line){
  const s = String(line||"");
  if(/^S\d+\b/.test(s)) return "scene";
  if(s.startsWith("?")) return "oracle";
  if(s.startsWith("@")) return "action";
  if(s.startsWith("d:")) return "roll";
  if(s.startsWith("->")) return "consequence";
  if(s.startsWith("=>")) return "consequence";
  if(s === "[COMBAT]" || s === "[/COMBAT]") return "combat";
  return "raw";
}

function markupTags(escaped){
  // Light markup: any [BRACKET] chunk becomes a pill; [ITEM]-style
  // message tags get the accented .item style, same as the story cards.
  return escaped.replace(/\[([^\[\]]+)\]/g, (full, inner)=>{
    const up = String(inner).toUpperCase();
    const isItem = /^(ITEM|PC|F|N|L|E|THREAD|CLOCK|TRACK|TIMER|COMBAT)/.test(up);
    return `<span class="tag${isItem?" item":""}">[${inner}]</span>`;
  });
}

function renderLonelogView(g){
  const box = $("lonelog-view");
  const lines = lonelogLines(g);
  if(!lines.length){
    box.innerHTML = `<span class="muted">No log yet — start playing and each beat appends here, same as the Story view.</span>`;
    return;
  }
  box.innerHTML = lines.map(l=>`<div class="lonelog-ev ${lonelogClass(l)}">${markupTags(esc(l))}</div>`).join("");
}

function renderLonelogRaw(g){
  $("lonelog-raw").textContent = lonelogRawText(g) || "(empty)";
}

function renderStorySection(g){
  renderStory(g);
  renderLonelogView(g);
  renderLonelogRaw(g);
  const showStory = storyView === "story";
  const showLonelog = storyView === "lonelog";
  const showRaw = storyView === "raw";
  $("story").style.display = showStory ? "" : "none";
  $("lonelog-view").style.display = showLonelog ? "" : "none";
  $("lonelog-raw-wrap").style.display = showRaw ? "" : "none";
  $("story-controls").style.display = showStory ? "" : "none";
  $("lonelog-controls").style.display = showLonelog ? "" : "none";
  document.querySelectorAll("[data-storyview]").forEach(b=>{
    b.classList.toggle("active", b.dataset.storyview === storyView);
  });
}

function renderDebug(g){
  $("debug").style.display = "";
  const showState = debugView === "state";
  $("debug-pre").style.display = showState ? "" : "none";
  $("debug-lonelog").style.display = showState ? "none" : "";
  if(showState){
    $("debug-pre").textContent = JSON.stringify(g, null, 2);
  } else {
    $("debug-lonelog").textContent = lonelogRawText(g) || "(empty)";
  }
  document.querySelectorAll("[data-debugview]").forEach(b=>{
    b.classList.toggle("active", b.dataset.debugview === debugView);
  });
}

window.pick = async function(cat){
  if(!gameId) return;
  const cards = document.querySelectorAll(".choice-card[data-pick]");
  cards.forEach(c=>c.style.pointerEvents="none");
  try {
    const data = await fetchJSON(`/api/games/${gameId}/choose`, {method:"POST", body: JSON.stringify({pick:cat})});
    // data contains {turn,next_turn,clock,game}
    const g = data.game || data;
    renderGame(g);
  } catch(e){
    alert("Pick failed: "+e.message);
    cards.forEach(c=>c.style.pointerEvents="");
  }
};

window.autoOnce = async function(){
  if(!gameId) return;
  try {
    const data = await fetchJSON(`/api/games/${gameId}/auto`, {method:"POST", body: JSON.stringify({})});
    renderGame(data.game || data);
  } catch(e){ alert("Auto failed: "+e.message); }
};

function scheduleAuto(){
  stopAuto();
  if(!gameId || !lastGame || lastGame.completed) return;
  const delay = parseInt($("auto-delay").value,10)||1400;
  autoTimer = setTimeout(async ()=>{
    if(!gameId || !$("auto").checked) return;
    await autoOnce();
    if(lastGame && !lastGame.completed && $("auto").checked) scheduleAuto();
  }, delay);
}
function stopAuto(){ if(autoTimer){ clearTimeout(autoTimer); autoTimer=null; } }

$("btn-campaign").addEventListener("click", runCampaign);
$("campaign-kind").addEventListener("change", ()=>{
  const winter = $("campaign-kind").value === "dead-of-winter";
  $("campaign-style-label").style.display = winter ? "" : "none";
  $("campaign-rulings").style.display = winter ? "none" : "";
  $("winter-rulings").style.display = winter ? "" : "none";
  $("campaign-help").textContent = winter
    ? "The chosen trait and style affect the Dead of Winter dice pool."
    : "The Goblin trait is recorded. Use action rulings to identify where the trait, concept, and danger apply.";
});
$("btn-start").addEventListener("click", startScene);
$("btn-restart").addEventListener("click", ()=>{ stopAuto(); gameId=null; lastGame=null; $("play").style.display="none"; $("story-sec").style.display="none"; $("debug").style.display="none"; $("turn-area").innerHTML=""; $("story").innerHTML=""; });
$("auto").addEventListener("change", ()=>{ if($("auto").checked) scheduleAuto(); else stopAuto(); });
$("auto-delay").addEventListener("change", ()=>{ if($("auto").checked) scheduleAuto(); });
["toggle-choices","toggle-chosen","toggle-rolls","show-rolls","btn-hide-choices"].forEach(id=>{
  const el = $(id);
  if(!el) return;
  if(el.id==="btn-hide-choices"){
    el.addEventListener("click", ()=>{
      document.body.dataset.hideNonChosen = document.body.dataset.hideNonChosen==="1" ? "0":"1";
      el.textContent = document.body.dataset.hideNonChosen==="1" ? "Show all options" : "Hide non-chosen";
      if(lastGame) renderStorySection(lastGame);
    });
  } else {
    el.addEventListener("change", ()=>{ if(lastGame){ renderGame(lastGame); } });
  }
});
$("btn-copy").addEventListener("click", ()=>{
  const txt = $("story").innerText || "";
  navigator.clipboard.writeText(txt).then(()=>{ $("btn-copy").textContent="Copied"; setTimeout(()=>$("btn-copy").textContent="Copy story",1200); });
});
$("btn-copy-lonelog").addEventListener("click", ()=>{
  const txt = $("lonelog-view").innerText || "";
  navigator.clipboard.writeText(txt).then(()=>{ $("btn-copy-lonelog").textContent="Copied"; setTimeout(()=>$("btn-copy-lonelog").textContent="Copy lonelog",1200); });
});
$("btn-copy-raw").addEventListener("click", ()=>{
  const txt = $("lonelog-raw").textContent || "";
  navigator.clipboard.writeText(txt).then(()=>{ $("btn-copy-raw").textContent="Copied"; setTimeout(()=>$("btn-copy-raw").textContent="Copy raw",1200); });
});
document.querySelectorAll("[data-storyview]").forEach(b=>{
  b.addEventListener("click", ()=>{
    storyView = b.dataset.storyview;
    if(lastGame) renderStorySection(lastGame);
  });
});
document.querySelectorAll("[data-debugview]").forEach(b=>{
  b.addEventListener("click", ()=>{
    debugView = b.dataset.debugview;
    if(lastGame) renderDebug(lastGame);
  });
});

// init
loadTemplates();
loadCampaignMethods();
loadWinterChallenges();
