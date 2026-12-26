// No network or microphone required: simulate the browser's speech events.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");
const code = fs.readFileSync(path.join(__dirname, "../voice_capture/capture.js"), "utf8");

function setup(supported = true) {
  const messages = [], hooks = {};
  const nodes = Object.fromEntries(["start", "stop", "language", "status"].map(id =>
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
  const win = {parent, addEventListener:(name, fn) => {handlers[name] = fn;}};
  if (supported) win.SpeechRecognition = FakeRecognizer;
  vm.runInNewContext(code, {window:win, document:{getElementById:id=>nodes[id], body:{getBoundingClientRect:()=>({height:70})}}, Date});
  const render = enabled => handlers.message({source:parent, data:{type:"streamlit:render", args:{enabled}}});
  const values = () => messages.filter(m=>m.type==="streamlit:setComponentValue");
  return {nodes, hooks, render, messages, values, current:()=>recognizer};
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
console.log("Voice capture mock-browser checks passed.");
