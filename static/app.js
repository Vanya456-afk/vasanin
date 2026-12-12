const chats = {
  mira: {name:"Мира",initial:"М",handle:"@mira",about:"Люблю дизайн, музыку и интересные идеи.",status:"в сети",avatar:"a1",messages:[
    {text:"Привет! Как продвигается наш проект?",time:"18:36",mine:false},
    {text:"Отлично! Сейчас собираю основу интерфейса.",time:"18:39",mine:true},
    {text:"Уже посмотрела! Очень красиво ✨",time:"18:42",mine:false}
  ]},
  team: {name:"Команда",initial:"К",handle:"@team",about:"Общий чат команды.",status:"был(а) недавно",avatar:"a2",messages:[{text:"Всем привет! Как дела с макетом?",time:"17:40",mine:false},{text:"Алекс: отправил макет",time:"17:56",mine:false}]},
  alex: {name:"Алекс",initial:"А",handle:"@alex",about:"Участник команды.",status:"в сети",avatar:"a3",messages:[{text:"Договорились, до связи!",time:"16:20",mine:false}]},
  design: {name:"Design Club",initial:"D",handle:"@designclub",about:"Сообщество о дизайне.",status:"канал",avatar:"a4",messages:[{text:"Новый пост в канале",time:"Вчера",mine:false}]},
  saved: {name:"Избранное",initial:"✦",handle:"Личное пространство",about:"Твои сохранённые сообщения.",status:"только ты",avatar:"saved",messages:[{text:"Заметки и сохранённые сообщения",time:"Пн",mine:false}]}
};
let activeChat = "mira";
const $ = (id) => document.getElementById(id);
const area = $("messagesArea");
function toast(message) {
  const el = $("toast");
  if (!el) return;
  el.textContent = message;
  el.classList.add("show");
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => el.classList.remove("show"), 2200);
}
function renderMessages() {
  const chat = chats[activeChat];
  area.innerHTML = '<div class="date-divider"><span>СЕГОДНЯ</span></div>';
  chat.messages.forEach(message => {
    const row = document.createElement("div");
    row.className = "message-row" + (message.mine ? " mine" : "");
    if (!message.mine) {
      const avatar = document.createElement("div");
      avatar.className = "avatar tiny " + chat.avatar;
      avatar.textContent = chat.initial;
      row.appendChild(avatar);
    }
    const content = document.createElement("div");
    const bubble = document.createElement("div");
    bubble.className = "bubble " + (message.mine ? "outgoing" : "incoming");
    bubble.textContent = message.text;
    const time = document.createElement("time");
    time.className = "msg-time";
    time.textContent = message.time + (message.mine ? "  ✓✓" : "");
    content.append(bubble, time);
    row.appendChild(content);
    area.appendChild(row);
  });
  area.scrollTop = area.scrollHeight;
}
function openChat(id) {
  if (!chats[id]) return;
  activeChat = id;
  const chat = chats[id];
  $("headName").textContent = chat.name;
  $("headAvatar").textContent = chat.initial;
  $("headAvatar").className = "avatar " + chat.avatar;
  $("headStatus").textContent = chat.status;
  $("detailName").textContent = chat.name;
  $("detailAvatar").textContent = chat.initial;
  $("detailAvatar").className = "avatar hero-avatar " + chat.avatar;
  $("detailHandle").textContent = chat.handle;
  $("detailAbout").textContent = chat.about;
  document.querySelectorAll(".chat-item").forEach(item => item.classList.toggle("selected", item.dataset.chat === id));
  renderMessages();
}
document.querySelectorAll(".chat-item").forEach(item => item.addEventListener("click", () => openChat(item.dataset.chat)));
$("messageForm").addEventListener("submit", event => {
  event.preventDefault();
  const input = $("messageInput");
  const value = input.value.trim();
  if (!value) return;
  const now = new Date();
  const time = now.toLocaleTimeString("ru-RU",{hour:"2-digit",minute:"2-digit"});
  chats[activeChat].messages.push({text:value,time,mine:true});
  input.value = "";
  renderMessages();
});
$("searchInput").addEventListener("input", event => {
  const query = event.target.value.toLowerCase().trim();
  document.querySelectorAll(".chat-item").forEach(item => {
    const chat = chats[item.dataset.chat];
    item.hidden = !((chat.name + " " + chat.handle + " " + chat.messages.map(m=>m.text).join(" ")).toLowerCase().includes(query));
  });
});
$("newChat").addEventListener("click", () => toast("Создание чатов скоро появится"));
document.querySelectorAll(".filter").forEach(button => button.addEventListener("click", () => {
  document.querySelectorAll(".filter").forEach(item => item.classList.remove("active"));
  button.classList.add("active");
  if (button.textContent.trim() !== "Все") toast("Этот фильтр пока демонстрационный");
}));
document.querySelectorAll(".rail-btn,.head-actions .icon-btn,.quick-actions button,.attach,.emoji,.dots,.details-top .icon-btn,.danger-action").forEach(button => {
  button.addEventListener("click", () => toast("Эта функция появится в следующих обновлениях"));
});
openChat(activeChat);
