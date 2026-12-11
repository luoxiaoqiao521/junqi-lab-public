// Run the production replay scripts and the generated seek command with DOM stubs.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { createHash } = require('node:crypto');

class Element {
  constructor() {
    this.children = [];
    this.value = '0';
    this.disabled = false;
    this.hidden = false;
    this.textContent = '';
  }
  appendChild(element) { this.children.push(element); }
  replaceChildren() { this.children = []; }
  setAttribute() {}
}

function viewer(page, card, replay) {
  const elements = new Map();
  function get(id) {
    if (!elements.has(id)) elements.set(id, new Element());
    return elements.get(id);
  }
  const context = vm.createContext({
    window: {},
    document: { getElementById: get, createElement: () => new Element(),
      createElementNS: () => new Element() },
    setInterval: () => 1,
    clearInterval: () => {},
  });
  for (const [, file, inline] of page.text.matchAll(/<script(?: src="([^"]+)")?>([\s\S]*?)<\/script>/g)) {
    const script = file ? fs.readFileSync(path.resolve(page.dir, file), 'utf8') : inline;
    vm.runInContext(script, context, { timeout: 10000 });
  }
  assert.equal(context.window.JUNQI_LOG, replay.toString('utf8'));
  assert.equal(vm.runInContext('index', context), card.ply);
  assert.equal(get('timeline').value, card.ply);
  assert.equal(get('view').value, '4');
  assert.equal(get('error').hidden, true);
  assert.equal(vm.runInContext('frames[index].turn', context), card.seat);
  assert.deepEqual(JSON.parse(vm.runInContext('JSON.stringify(frames[index+1].event.slice(1,3))', context)),
    card.played_move);
  const legal = vm.runInContext('frames[index].truth[frames[index+1].event[1]]', context);
  assert.equal(legal, card.played.rank);
}

const library = path.resolve(process.argv[2]);
const source = new Map();
const sets = new Map();
let total = 0;
for (const split of ['fix','holdout','right']) {
  const directory = path.join(library, split);
  for (const file of fs.existsSync(directory) ? fs.readdirSync(directory) : []) {
    if (!file.endsWith('.json')) continue;
    const card = JSON.parse(fs.readFileSync(path.join(directory, file), 'utf8'));
    assert.equal(sets.get(card.layout) ?? split, split);
    sets.set(card.layout, split);
    if (!source.has(card.seed)) {
      const replay = fs.readFileSync(path.resolve(directory, card.replay));
      source.set(card.seed, [replay, createHash('sha256').update(replay).digest('hex')]);
    }
    const [replay, digest] = source.get(card.seed);
    assert.equal(card.replay_sha256, digest);
    const page = fs.readFileSync(path.join(directory, file.replace(/\.json$/, '.html')), 'utf8');
    viewer({ dir: directory, text: page }, card, replay);
    total++;
  }
}
const summary = JSON.parse(fs.readFileSync(path.join(library, 'summary.json'), 'utf8'));
assert.equal(total, summary.confirmed + summary.right);
console.log(`PASS production viewer focused on ${total} positions in ${source.size} checked replays`);
