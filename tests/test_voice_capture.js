// No network or microphone required: simulate the browser's speech events.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");
const code = fs.readFileSync(path.join(__dirname, "../voice_capture/capture.js"), "utf8");

function setup(supported = true) {
  const messages = [], hooks = {};
  const nodes = Object.fromEntries(["start", "stop", "language", "status", "mute", "stop-speech"].map(id =>
    [id, {disabled: false, value: "en-IN", textContent: "", addEventListener: (name, fn) => {hooks[id+"-"+name] = fn;}}]));
  const parent = {postMessage: m => messages.push(m)};
  const handlers = {};
  let recognizer;
  class FakeRecognizer {
    constructor() {recognizer = this;}
    start() {this.onstart();}
    stop() {this.onend();}
    abort() {this.onend();}
  }
  const utterances = [];
  const win = {parent, addEventListener:(name, fn) => {handlers[name] = fn;},
    speechSynthesis:{speak:u=>utterances.push(u),cancel:()=>{}},
    SpeechSynthesisUtterance:class {constructor(text){this.text=text;}}};
  if (supported) win.SpeechRecognition = FakeRecognizer;
  vm.runInNewContext(code, {window:win, document:{getElementById:id=>nodes[id], body:{getBoundingClientRect:()=>({height:70})}}, Date});
  const render = (enabled, conversation=false, extra={}) => handlers.message({source:parent, data:{type:"streamlit:render", args:{enabled,conversation,...extra}}});
  const values = () => messages.filter(m=>m.type==="streamlit:setComponentValue");
  return {nodes, hooks, render, messages, values, utterances, current:()=>recognizer};
}

const ui = setup();
assert.equal(ui.nodes.start.disabled, true);
ui.render(true);
assert.equal(ui.nodes.start.disabled, false);
ui.hooks["start-click"]();
assert.equal(ui.nodes.stop.disabled, false);
const r = ui.current();
assert.equal(r.lang, "en-IN");
const result = [{transcript:"What sold most today?"}];
result.isFinal = true;
r.onresult({results:[result]});
assert.equal(ui.values().length, 0);
r.onend();
assert.equal(ui.values().length, 1);
assert.equal(ui.values()[0].value.transcript, "What sold most today?");
assert.equal(ui.values()[0].value.mode, "draft");
assert.equal(ui.nodes.start.disabled, false);
ui.hooks["start-click"]();
ui.current().onerror({error:"not-allowed"});
ui.current().onend();
assert.equal(ui.values().length, 1);
assert.match(ui.nodes.status.textContent,/denied/);
ui.render(false);
assert.equal(ui.nodes.start.disabled,true);

const unsupported = setup(false);
unsupported.render(true);
assert.equal(unsupported.nodes.start.disabled,true);
assert.match(unsupported.nodes.status.textContent,/not supported/);
const auto = setup();
auto.render(true,true);
auto.hooks["start-click"]();
auto.current().onresult({results:[result]});
auto.current().onend();
assert.equal(auto.values().length,1);
assert.equal(auto.values()[0].value.mode,"conversation");
const id=auto.values()[0].value.id;
assert.equal(auto.nodes.start.disabled,true);
auto.render(true,true,{done_id:"unrelated",reply:{id:"unrelated",text:"Wrong reply"}});
assert.equal(auto.utterances.length,0);
auto.render(true,true,{done_id:id,reply:{id,text:"Verified answer."}});
assert.equal(auto.utterances.length,1);
assert.equal(auto.utterances[0].text,"Verified answer.");
assert.equal(auto.nodes.start.disabled,false);
auto.render(true,true,{done_id:id,reply:{id,text:"Verified answer."}});
assert.equal(auto.utterances.length,1);
auto.utterances[0].onend();
auto.hooks["start-click"]();
auto.current().onresult({results:[result]});
auto.current().onend();
const nextId=auto.values()[1].value.id;
auto.nodes.mute.checked=true;
auto.render(true,true,{done_id:nextId,reply:{id:nextId,text:"Muted response"}});
assert.equal(auto.utterances.length,1);
console.log("Voice capture and conversation mock-browser checks passed.");
