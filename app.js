const state = { user: null, cars: [], dashboard: null, page: "explore", selected: null };
const $ = selector => document.querySelector(selector);

uiMediator.register("navigation", {
  click: async ({ button }) => {
    if (!button.dataset.page) return false;
    navigate(button.dataset.page);
    return true;
  }
});
//component registration for listings, cars, account, messages, trips, and notifications
uiMediator.register("listings", {
  click: async ({ button }) => {
    if (button.id === "host-button" || button.dataset.action === "new-listing") {
      listingModal(); return true;
    }
    if (button.dataset.action === "edit") {
      listingModal(state.allCars.find(car => car.id === Number(button.dataset.id)));
      return true;
    }
    return false;
  }
});

uiMediator.register("cars", {
  click: async ({ button }) => {
    const action = button.dataset.action;
    if (action === "details" || action === "watch") {
      const car = state.cars.find(item => item.id === Number(button.dataset.id));
      if (car) carModal(car, action === "watch" ? "watch" : "book");
      return true;
    }
    if (action === "car-tab") {
      carModal(state.selected, button.dataset.tab);
      return true;
    }
    return false;
  }
});

uiMediator.register("account", {
  click: async ({ button }) => {
    if (button.id === "account-button") {
      if (!state.user) authModal("login");
      else showModal(`Hi, ${state.user.name}`, state.user.email,
        `<p class="detail-meta">Demo balance: ${money(state.user.balance)}</p><button class="primary-button" data-action="logout">Log out</button>`);
      return true;
    }
    if (button.dataset.action === "logout") {
      await api("logout", {});
      closeModal(); await refresh(); navigate("explore"); toast("Signed out.");
      return true;
    }
    if (button.dataset.action === "login" || button.dataset.action === "register") {
      authModal(button.dataset.action);
      return true;
    }
    if (button.dataset.action === "forgot-password") {
      recoveryModal();
      return true;
    }
    return false;
  }
});

uiMediator.register("messages", {
  click: async ({ button }) => {
    if (button.dataset.action !== "reply") return false;
    replyModal(button.dataset.car, button.dataset.recipient, button.dataset.name, button.dataset.carName);
    return true;
  }
});

uiMediator.register("trips", {
  click: async ({ button }) => {
    const action = button.dataset.action;
    if (action !== "pay" && action !== "cancel-booking" && action !== "unwatch") return false;
    if (action === "unwatch") {
      const result = await api("unwatch", { watch_id: button.dataset.id });
      await refresh(); toast(result.message);
    } else {
      const result = await api("booking-action", {
        booking_id: button.dataset.id,
        action: action === "pay" ? "pay" : "cancel"
      });
      await refresh(); toast(result.message);
    }
    return true;
  }
});

uiMediator.register("notifications", {
  click: async ({ button }) => {
    if (button.dataset.action !== "mark-read") return false;
    await uiMediator.markNotificationsRead(api, refresh, toast);
    return true;
  },
  dashboardChanged: () => {
    const unread = state.dashboard?.notifications.some(notification => !notification.is_read);
    $("#unread-dot").hidden = !unread;
    if (state.user) renderInbox();
  }
});
const esc = value => String(value ?? "").replace(/[&<>"']/g, char => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[char]));
const money = cents => `$${(cents / 100).toFixed(cents % 100 ? 2 : 0)}`;
const date = value => value ? value.replace("T", " ") : "";
const nameOf = car => `${car.year} ${car.make} ${car.model}`;
const fields = form => Object.fromEntries(new FormData(form).entries());
// Fetches data from the API, handling both GET and POST requests, and returns the parsed JSON response.
async function api(path, data) {
  const options = data === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data)
  };
  const response = await fetch(`/api/${path}`, options);
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "Something went wrong.");
  return result;
}

let toastTimer;
// Displays a temporary toast notification\
function toast(message, error = false) {
  const element = $("#toast");
  element.textContent = message;
  element.className = `show${error ? " error" : ""}`;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { element.className = ""; }, 4500);
}
// Refreshes the user session
async function refreshSession() {
  state.user = (await api("session")).user;
  $("#account-label").textContent = state.user ? state.user.name.split(" ")[0] : "Log in";
  if (state.user) {
    state.dashboard = await api("dashboard");
    state.user = state.dashboard.user;
  } else state.dashboard = null;
  uiMediator.updateNotifications(state.dashboard);
}
// Loads the list of cars
async function loadCars() {
  const search = new URLSearchParams(fields($("#search-form")));
  state.cars = (await api(`cars?${search}`)).cars;
  renderCars();
}
// Renders the list of cars in the UI
function renderCars() {
  const cars = state.cars;
  $("#result-count").textContent = `${cars.length} ${cars.length === 1 ? "car" : "cars"} to explore`;
  $("#cars-grid").innerHTML = cars.length ? cars.map(car => `
    <article class="car-card">
      <div class="car-image"><span class="image-placeholder">Image placeholder</span><button class="watch-button" data-action="watch" data-id="${car.id}">Watch this car</button></div>
      <div class="car-body"><div class="car-location">${esc(car.location)}</div>
      <h3 class="car-title">${esc(nameOf(car))}</h3><div class="car-meta">${Number(car.mileage).toLocaleString()} miles &nbsp;·&nbsp; Hosted by ${esc(car.owner_name)}</div>
      <div class="card-bottom"><div class="price">${money(car.price)} <small>/ day</small></div><button class="details-button" data-action="details" data-id="${car.id}">View details</button></div></div>
    </article>`).join("") : `<div class="empty">No cars found. Try another location or date range.</div>`;
}
// Renders the user's trips, watches, and listings in the UI
function showModal(title, subtitle, content) {
  $("#modal-content").innerHTML = `<div class="modal-head"><div><h2>${esc(title)}</h2>${subtitle ? `<p>${esc(subtitle)}</p>` : ""}</div><button class="close-button" data-action="close" aria-label="Close">×</button></div><div class="modal-body">${content}</div>`;
  if (!$("#modal").open) $("#modal").showModal();
}
function closeModal() { if ($("#modal").open) $("#modal").close(); }
function field(label, name, type = "text", value = "", extra = "") {
  return `<label class="field">${esc(label)}<input name="${name}" type="${type}" value="${esc(value)}" ${extra}></label>`;
}
// Checks if the user is logged in
function requireLogin() {
  if (state.user) return true;
  authModal("login");
  toast("Sign in to continue.");
  return false;
}
//Authentication modal for login
function authModal(mode) {
  const register = mode === "register";
  showModal(register ? "Create an account" : "Log in", "Manage your cars and rental requests.", `
    <form id="auth-form" data-mode="${mode}"><div class="form-grid">
      ${register ? field("Full name", "name", "text", "", "required maxlength=80 autocomplete=name") : ""}
      ${field("Email address", "email", "email", "", "required maxlength=254 autocomplete=email")}
      ${field("Password", "password", "password", "", `required minlength=8 maxlength=256 autocomplete=${register ? "new-password" : "current-password"}`)}
      ${register ? `<div class="full form-note">Choose three different security questions and answers. Answers are stored as hashes for a future recovery feature.</div>${[1, 2, 3].map(i => `${field(`Security question ${i}`, `question${i}`, "text", "", "required maxlength=200")}${field(`Answer ${i}`, `answer${i}`, "text", "", "required maxlength=200")}`).join("")}` : ""}
    </div><div class="form-actions"><button class="primary-button">${register ? "Create account" : "Log in"}</button>${register ? "" : `<button type="button" class="text-button" data-action="forgot-password">Forgot password?</button>`}<button type="button" class="text-button" data-action="${register ? "login" : "register"}">${register ? "Already have an account? Log in" : "New here? Create an account"}</button></div></form>`);
}
//Handles password recovery
function recoveryModal() {
  showModal("Recover your password", "Answer the three security questions for this account.", `
    <form id="recovery-email-form"><div class="form-grid">
      ${field("Email address", "email", "email", "", "required maxlength=254 autocomplete=email")}
    </div><div class="form-actions"><button class="primary-button">Get security questions</button></div></form>`);
}
//Handles recovery questions
function recoveryQuestionsModal(email, questions) {
  showModal("Verify security questions", "All three answers must match before the password can change.", `
    <form id="recovery-reset-form" data-email="${esc(email)}"><div class="form-grid">
      ${questions.map((question, index) => field(question, `answer${index + 1}`, "text", "", "required maxlength=200 autocomplete=off")).join("")}
      ${field("New password", "new_password", "password", "", "required minlength=8 maxlength=256 autocomplete=new-password")}
    </div><div class="form-actions"><button class="primary-button">Reset password</button></div></form>`);
}

function listingModal(car = {}) {
  if (!requireLogin()) return;
  showModal(car.id ? "Edit car listing" : "List a car", "Enter the vehicle details and availability.", `
    <form id="listing-form" data-id="${car.id || ""}"><div class="form-grid">
      ${field("Make", "make", "text", car.make, "required maxlength=80")}
      ${field("Model", "model", "text", car.model, "required maxlength=80")}
      ${field("Year", "year", "number", car.year, "required min=1900 max=2100")}
      ${field("Mileage", "mileage", "number", car.mileage, "required min=0 max=10000000")}
      ${field("Pickup location", "location", "text", car.location, "required maxlength=120")}
      ${field("Price per day ($)", "price", "number", car.price ? car.price / 100 : "", "required min=1 max=1000000 step=1")}
      ${field("Available from", "available_from", "datetime-local", car.available_from, "required")}
      ${field("Available until", "available_to", "datetime-local", car.available_to, "required")}
      <label class="field full">Description<textarea name="description" maxlength="1000">${esc(car.description || "")}</textarea></label>
      <input type="hidden" name="image" value="${esc(car.image || "")}">
    </div><div class="form-actions"><button class="primary-button">Save listing</button></div></form>`);
}
// Handles the car details modal
function carModal(car, tab = "book") {
  state.selected = car;
  const isOwner = state.user?.id === car.owner_id;
  const search = fields($("#search-form"));
  showModal(nameOf(car), `Hosted by ${car.owner_name} · ${car.location}`, `
    <div class="modal-image"><span class="image-placeholder">Image placeholder</span></div>
    <div class="detail-meta">${Number(car.mileage).toLocaleString()} miles · Available ${esc(date(car.available_from))} to ${esc(date(car.available_to))}<br>${esc(car.description || "Ready for your next adventure.")}</div>
    <div class="detail-price">${money(car.price)} <small>/ day</small></div>
    ${isOwner ? `<button class="primary-button" data-action="edit" data-id="${car.id}">Edit listing</button>` : `
      <div class="divider"></div><div class="modal-tabs"><button class="${tab === "book" ? "selected" : ""}" data-action="car-tab" data-tab="book">Book a trip</button><button class="${tab === "watch" ? "selected" : ""}" data-action="car-tab" data-tab="watch">Watch this car</button><button class="${tab === "message" ? "selected" : ""}" data-action="car-tab" data-tab="message">Message host</button></div>
      ${tab === "message" ? `<form id="message-form" data-car="${car.id}" data-recipient="${car.owner_id}"><label class="field">Your message<textarea name="body" required maxlength="2000" placeholder="Hi! I have a question about your car..."></textarea></label><div class="form-actions"><button class="primary-button">Send message</button></div></form>` : `
      <form id="${tab === "book" ? "book-form" : "watch-form"}" data-car="${car.id}"><div class="form-grid">
      ${field("From", "start", "datetime-local", search.start, "required")}${field("Until", "end", "datetime-local", search.end, "required")}
      ${tab === "watch" ? field("Maximum price per day ($)", "max_price", "number", car.price / 100, "required min=1 max=1000000 step=1") : ""}
      </div><p class="form-note">${tab === "book" ? "Charged by 24-hour period, rounded up. Your request holds these dates until paid or cancelled." : "We'll notify you in-app when these dates are available at or below your price."}</p><div class="form-actions"><button class="primary-button">${tab === "book" ? "Request trip" : "Save watch"}</button></div></form>`}`}`);
}
// Handles the replies
function replyModal(carId, recipientId, recipientName, carName) {
  showModal(`Message ${recipientName}`, `About ${carName}`, `<form id="message-form" data-car="${carId}" data-recipient="${recipientId}"><label class="field">Your message<textarea name="body" required maxlength="2000"></textarea></label><div class="form-actions"><button class="primary-button">Send message</button></div></form>`);
}
// Renders the user's trips
function renderTrips() {
  if (!state.user) {
    $("#trips-page").innerHTML = `<div class="interior-head"><div><div class="section-kicker">YOUR DRIVE, YOUR WAY</div><h1>Your trips & listings.</h1><p class="interior-intro">All your DriveShare activity in one place.</p></div></div><div class="panel">Sign in to see your trips, watches, and listings. <button class="text-button" data-action="login">Log in →</button></div>`;
    return;
  }
  const d = state.dashboard;
  const ownCars = state.allCars.filter(c => c.owner_id === state.user.id);
  const bookings = d.bookings.map(b => `<div class="item"><span class="status ${esc(b.status)}">${esc(b.status)}</span><h3>${esc(nameOf(b))}</h3><p>${esc(date(b.start))} → ${esc(date(b.end))}</p><p>${b.renter_id === state.user.id ? `Host: ${esc(b.owner_name)}` : `Renter: ${esc(b.renter_name)}`} · ${money(b.amount)}</p><div class="item-actions">${b.status === "pending" && b.renter_id === state.user.id ? `<button class="small-button" data-action="pay" data-id="${b.id}">Pay ${money(b.amount)}</button>` : ""}${b.status === "pending" ? `<button class="small-button secondary" data-action="cancel-booking" data-id="${b.id}">Cancel request</button>` : ""}<button class="small-button secondary" data-action="reply" data-car="${b.car_id}" data-recipient="${b.renter_id === state.user.id ? b.owner_id : b.renter_id}" data-name="${esc(b.renter_id === state.user.id ? b.owner_name : b.renter_name)}" data-car-name="${esc(nameOf(b))}">Message</button></div></div>`).join("");
  const watches = d.watches.map(w => `<div class="item"><h3>${esc(nameOf(w))}</h3><p>${esc(date(w.start))} → ${esc(date(w.end))} · Up to ${money(w.max_price)}/day</p><p>${w.matching ? "Currently matches" : "Waiting for a match"}</p><button class="small-button secondary" data-action="unwatch" data-id="${w.id}">Remove watch</button></div>`).join("");
  const listings = ownCars.map(c => `<div class="item"><h3>${esc(nameOf(c))}</h3><p>${esc(c.location)} · ${money(c.price)}/day</p><button class="small-button secondary" data-action="edit" data-id="${c.id}">Edit listing</button></div>`).join("");
  $("#trips-page").innerHTML = `<div class="interior-head"><div><div class="section-kicker">YOUR DRIVE, YOUR WAY</div><h1>Your trips & listings.</h1><p class="interior-intro">All your DriveShare activity in one place.</p></div><div class="balance">Demo balance <strong>${money(state.user.balance)}</strong></div></div><div class="panel-grid"><div><div class="panel"><h2>Trips & requests</h2>${bookings || `<p class="interior-intro">No trips yet. Your next adventure awaits.</p>`}</div><div class="panel"><h2>Watched cars</h2>${watches || `<p class="interior-intro">Save a watch to hear when a car matches your plans.</p>`}</div></div><div><div class="panel"><h2>Your listings</h2>${listings || `<p class="interior-intro">You haven't listed a car yet.</p>`}<div class="item-actions"><button class="small-button" data-action="new-listing">+ List your car</button></div></div></div></div>`;
}
//Renders the user's inbox
function renderInbox() {
  if (!state.user) {
    $("#inbox-page").innerHTML = `<div class="interior-head"><div><div class="section-kicker">STAY IN THE LOOP</div><h1>Your inbox.</h1><p class="interior-intro">Messages and updates, all together.</p></div></div><div class="panel">Sign in to see your inbox. <button class="text-button" data-action="login">Log in →</button></div>`;
    return;
  }
  const d = state.dashboard;
  const notifications = d.notifications.map(n => `<div class="item"><p>${n.is_read ? "" : "<strong>NEW · </strong>"}${esc(n.text)}</p><p>${esc(n.created_at)} UTC</p></div>`).join("");
  const messages = d.messages.map(m => {
    const sent = m.sender_id === state.user.id;
    return `<div class="item"><h3>${sent ? `To ${esc(m.recipient_name)}` : `From ${esc(m.sender_name)}`} · ${esc(m.make)} ${esc(m.model)}</h3><p>${esc(m.body)}</p><p>${esc(m.created_at)} UTC</p><button class="small-button secondary" data-action="reply" data-car="${m.car_id}" data-recipient="${sent ? m.recipient_id : m.sender_id}" data-name="${esc(sent ? m.recipient_name : m.sender_name)}" data-car-name="${esc(`${m.make} ${m.model}`)}">Reply</button></div>`;
  }).join("");
  $("#inbox-page").innerHTML = `<div class="interior-head"><div><div class="section-kicker">STAY IN THE LOOP</div><h1>Your inbox.</h1><p class="interior-intro">Messages and updates, all together.</p></div></div><div class="panel-grid"><div class="panel"><h2>Messages</h2>${messages || `<p class="interior-intro">No messages yet.</p>`}</div><div class="panel"><h2>Notifications</h2>${notifications || `<p class="interior-intro">You're all caught up.</p>`}${d.notifications.some(n => !n.is_read) ? `<button class="small-button secondary" data-action="mark-read">Mark all as read</button>` : ""}</div></div>`;
}
//Refreshes the session, loads cars, and renders trips and inbox
async function refresh() {
  await refreshSession();
  state.allCars = (await api("cars")).cars;
  await loadCars();
  renderTrips();
  renderInbox();
}
function navigate(page) {
  state.page = page;
  document.querySelectorAll(".page").forEach(el => { el.hidden = el.id !== `${page}-page`; });
  document.querySelectorAll(".nav-link").forEach(el => el.classList.toggle("active", el.dataset.page === page));
  window.scrollTo(0, 0);
}
// Initial page load
document.addEventListener("click", async event => {
  const button = event.target.closest("button");
  if (!button) return;
  try {
    if (await uiMediator.dispatch("click", { button })) return;
    if (button.dataset.page) { navigate(button.dataset.page); return; }
    if (button.id === "host-button") { listingModal(); return; }
    if (button.id === "account-button") {
      if (!state.user) authModal("login");
      else showModal(`Hi, ${state.user.name}`, state.user.email, `<p class="detail-meta">Demo balance: ${money(state.user.balance)}</p><button class="primary-button" data-action="logout">Log out</button>`);
      return;
    }
    const action = button.dataset.action;
    if (!action) return;
    if (action === "close") closeModal();
    else if (action === "login" || action === "register") authModal(action);
    else if (action === "new-listing") listingModal();
    else if (action === "edit") listingModal(state.allCars.find(c => c.id === Number(button.dataset.id)));
    else if (action === "details" || action === "watch") {
      const car = state.cars.find(c => c.id === Number(button.dataset.id));
      if (car) carModal(car, action === "watch" ? "watch" : "book");
    } else if (action === "car-tab") carModal(state.selected, button.dataset.tab);
    else if (action === "reply") replyModal(button.dataset.car, button.dataset.recipient, button.dataset.name, button.dataset.carName);
    else if (action === "logout") {
      await api("logout", {});
      closeModal(); await refresh(); navigate("explore"); toast("Signed out.");
    }
    else if (action === "pay" || action === "cancel-booking") {
      const result = await api("booking-action", { booking_id: button.dataset.id, action: action === "pay" ? "pay" : "cancel" });
      await refresh(); toast(result.message);
    } else if (action === "unwatch") {
      const result = await api("unwatch", { watch_id: button.dataset.id }); await refresh(); toast(result.message);
    } else if (action === "mark-read") {
      await uiMediator.markNotificationsRead(api, refresh, toast);
    }
  } catch (error) { toast(error.message, true); }
});
// Handles form submissions for various actions
document.addEventListener("submit", async event => {
  event.preventDefault();
  const form = event.target;
  try {
    if (form.id === "search-form") { await loadCars(); return; }
    if (form.id === "recovery-email-form") {
      const data = fields(form);
      const result = await api("recovery/questions", data);
      recoveryQuestionsModal(data.email, result.questions);
      return;
    }
    if (form.id === "recovery-reset-form") {
      const data = fields(form);
      const result = await api("recovery/reset", {
        email: form.dataset.email,
        answers: [data.answer1, data.answer2, data.answer3],
        new_password: data.new_password,
      });
      authModal("login");
      toast(result.message);
      return;
    }
    if (form.id === "auth-form") {
      const data = fields(form);
      if (form.dataset.mode === "register") {
        data.questions = [1, 2, 3].map(i => ({ question: data[`question${i}`], answer: data[`answer${i}`] }));
        const result = await api("register", data); authModal("login"); toast(result.message);
      } else {
        await api("login", data);
        closeModal(); await refresh(); toast("Welcome back!");
      }
      return;
    }
    if (!requireLogin()) return;
    let result;
    if (form.id === "listing-form") result = await api("cars", { ...fields(form), id: form.dataset.id });
    else if (form.id === "book-form") result = await api("book", { ...fields(form), car_id: form.dataset.car });
    else if (form.id === "watch-form") result = await api("watch", { ...fields(form), car_id: form.dataset.car });
    else if (form.id === "message-form") result = await api("message", { ...fields(form), car_id: form.dataset.car, recipient_id: form.dataset.recipient });
    if (result) { closeModal(); await refresh(); toast(result.message); }
  } catch (error) { toast(error.message, true); }
});

refresh().catch(error => toast(error.message, true));
