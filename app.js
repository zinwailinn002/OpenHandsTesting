// ================================================
// Todo List App
// Task တွေကို browser ရဲ့ localStorage ထဲမှာ သိမ်းထားလို့
// page ကို ပိတ်ပြီး ပြန်ဖွင့်ရင်လည်း မပျောက်ပါဘူး။
// ================================================

const STORAGE_KEY = "my-todos";

// HTML ထဲက element တွေကို ယူထားမယ်
const form = document.getElementById("todo-form");
const input = document.getElementById("todo-input");
const list = document.getElementById("todo-list");
const emptyMessage = document.getElementById("empty-message");
const counter = document.getElementById("counter");
const clearDoneButton = document.getElementById("clear-done");
const filterButtons = document.querySelectorAll(".filter");

// App ရဲ့ data (state)
let todos = loadTodos(); // [{ id, text, done }]
let currentFilter = "all"; // "all" | "active" | "done"

// ---------- သိမ်းခြင်း / ပြန်ဖတ်ခြင်း ----------

function loadTodos() {
  try {
    return JSON.parse(localStorage.getItem(STORAGE_KEY)) || [];
  } catch {
    return [];
  }
}

function saveTodos() {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(todos));
}

// ---------- ဂဏန်းကို မြန်မာဂဏန်း ပြောင်းခြင်း ----------

function toMyanmarNumber(number) {
  const digits = "၀၁၂၃၄၅၆၇၈၉";
  return String(number).replace(/\d/g, (d) => digits[d]);
}

// ---------- Task လုပ်ဆောင်ချက်များ ----------

function addTodo(text) {
  todos.push({ id: Date.now(), text, done: false });
  saveTodos();
  render();
}

function toggleTodo(id) {
  const todo = todos.find((t) => t.id === id);
  todo.done = !todo.done;
  saveTodos();
  render();
}

function deleteTodo(id) {
  todos = todos.filter((t) => t.id !== id);
  saveTodos();
  render();
}

function updateTodo(id, newText) {
  const todo = todos.find((t) => t.id === id);
  todo.text = newText;
  saveTodos();
  render();
}

function clearDone() {
  todos = todos.filter((t) => !t.done);
  saveTodos();
  render();
}

// ---------- Screen ပေါ်မှာ ပြခြင်း ----------

function render() {
  // လက်ရှိ filter အလိုက် ပြမယ့် task တွေကို ရွေးမယ်
  const visible = todos.filter((t) => {
    if (currentFilter === "active") return !t.done;
    if (currentFilter === "done") return t.done;
    return true;
  });

  list.innerHTML = "";
  visible.forEach((todo) => list.appendChild(createTodoElement(todo)));

  emptyMessage.classList.toggle("hidden", visible.length > 0);

  const remaining = todos.filter((t) => !t.done).length;
  counter.textContent = `${toMyanmarNumber(remaining)} ခု ကျန်သေး`;

  clearDoneButton.classList.toggle("hidden", !todos.some((t) => t.done));
}

function createTodoElement(todo) {
  const li = document.createElement("li");
  li.className = "todo-item" + (todo.done ? " done" : "");

  // Checkbox
  const checkbox = document.createElement("input");
  checkbox.type = "checkbox";
  checkbox.checked = todo.done;
  checkbox.addEventListener("change", () => toggleTodo(todo.id));

  // စာသား (textContent သုံးတာက HTML ထိုးထည့်ခံရတာကို ကာကွယ်ပေးတယ်)
  const span = document.createElement("span");
  span.className = "text";
  span.textContent = todo.text;
  span.addEventListener("dblclick", () => startEditing(li, span, todo));

  // ဖျက်တဲ့ ခလုတ်
  const deleteButton = document.createElement("button");
  deleteButton.className = "delete-button";
  deleteButton.textContent = "🗑️";
  deleteButton.title = "ဖျက်မယ်";
  deleteButton.addEventListener("click", () => deleteTodo(todo.id));

  li.append(checkbox, span, deleteButton);
  return li;
}

// Double-click နှိပ်ရင် စာသားကို ပြင်လို့ရအောင်
function startEditing(li, span, todo) {
  const editInput = document.createElement("input");
  editInput.className = "edit-input";
  editInput.value = todo.text;
  li.replaceChild(editInput, span);
  editInput.focus();

  let finished = false;
  const finish = (save) => {
    if (finished) return;
    finished = true;
    const newText = editInput.value.trim();
    if (save && newText) {
      updateTodo(todo.id, newText);
    } else {
      render(); // ပြင်တာ ပယ်ဖျက်ရင် မူလအတိုင်း ပြန်ပြ
    }
  };

  editInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") finish(true);
    if (e.key === "Escape") finish(false);
  });
  editInput.addEventListener("blur", () => finish(true));
}

// ---------- Event များ ----------

form.addEventListener("submit", (e) => {
  e.preventDefault(); // page reload မဖြစ်အောင်
  const text = input.value.trim();
  if (!text) return;
  addTodo(text);
  input.value = "";
  input.focus();
});

filterButtons.forEach((button) => {
  button.addEventListener("click", () => {
    currentFilter = button.dataset.filter;
    filterButtons.forEach((b) => b.classList.toggle("active", b === button));
    render();
  });
});

clearDoneButton.addEventListener("click", clearDone);

// App စဖွင့်ချိန်မှာ တစ်ခါ ပြမယ်
render();
