"use strict";

const board = document.querySelector("#cards");
const cards = Array.from(board.querySelectorAll("button"));
const status = document.querySelector("#turn-status");
const players = ["孩子", "大人"];
const labels = {wagon: board.dataset.wagon, leaf: board.dataset.leaf};
let faces;
let opened;
let matched;
let player;
let pending = null;

function render() {
  for (const [index, card] of cards.entries()) {
    const paired = matched.has(index);
    const shown = paired || opened.includes(index);
    const name = labels[faces[index]];
    card.dataset.state = paired ? "paired" : shown ? "open" : "closed";
    card.setAttribute("aria-label", "第 " + (index + 1) + " 张，" +
      (shown ? name + (paired ? "，已配对" : "，已翻开") : "背面"));
    card.setAttribute("aria-disabled", String(shown || pending !== null));
    card.tabIndex = paired ? -1 : 0;
    const contents = card.querySelector("span");
    contents.replaceChildren();
    if (shown) {
      const image = document.createElement("img");
      image.src = "cards/" + faces[index] + ".png";
      image.alt = "";
      contents.append(image);
    } else {
      contents.textContent = "？";
    }
  }
}

function reset() {
  if (pending !== null) window.clearTimeout(pending);
  pending = null;
  faces = ["wagon", "wagon", "leaf", "leaf"];
  for (let index = faces.length - 1; index > 0; index -= 1) {
    const other = Math.floor(Math.random() * (index + 1));
    [faces[index], faces[other]] = [faces[other], faces[index]];
  }
  opened = [];
  matched = new Set();
  player = 0;
  status.textContent = "轮到孩子，先翻一张。";
  render();
}

function flip(index) {
  if (pending !== null || opened.includes(index) || matched.has(index)) return;
  opened.push(index);
  if (opened.length === 1) {
    status.textContent = "翻到了" + labels[faces[index]] + "。再翻一张。";
    render();
    return;
  }
  const pair = faces[opened[0]] === faces[opened[1]];
  status.textContent = pair ? "找到一对。" : "这两张不一样，等一下再盖回去。";
  pending = window.setTimeout(() => {
    if (pair) for (const card of opened) matched.add(card);
    opened = [];
    pending = null;
    player = 1 - player;
    status.textContent = matched.size === cards.length
      ? "两对都找齐啦。今天玩到这里，谢谢你一起玩！"
      : "轮到" + players[player] + "，先翻一张。";
    render();
  }, pair ? 2500 : 1500);
  render();
}

for (const [index, card] of cards.entries()) {
  card.addEventListener("click", () => flip(index));
}
document.querySelector("#restart").addEventListener("click", reset);
reset();
