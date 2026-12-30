/* ── State ────────────────────────────────────────────── */
let cart     = [];
let products = [];
let scanLog  = [];
const TAX    = 0.05;

/* ── Socket.IO ───────────────────────────────────────── */
const socket = io();

socket.on('connect', () => {
  setStatus(true);
  toast('Server connected', 'success', '+');
});

socket.on('disconnect', () => {
  setStatus(false);
  toast('Server disconnected', 'error', '!');
});

socket.on('item_added', ({ item }) => {
  cart.push(item);
  addActivity('added', `${item.emoji} ${item.name} added`, item.scanned_at);
  renderCart();
  highlightProduct(item.uid);
  scrollCartToBottom();
  toast(`${item.emoji} ${item.name} - ₹${item.price}`, 'success', '+');
});

socket.on('cart_reset', ({ time }) => {
  cart = [];
  addActivity('reset', 'Cart cleared', time || now());
  renderCart();
  clearHighlights();
  toast('Cart cleared', 'info', '↺');
});

socket.on('duplicate_scan', ({ uid, name, time }) => {
  addActivity('duplicate', `${name || uid} already in cart`, time || now());
  toast(`Already in cart: ${name || uid}`, 'warn', '⚠');
});

socket.on('unknown_card', ({ uid, time }) => {
  addActivity('unknown', `Unknown tag: ${uid}`, time || now());
  toast(`Unknown tag: ${uid}`, 'error', '?');
});

/* ── Init ────────────────────────────────────────────── */
async function init() {
  startClock();
  await loadProducts();
  await loadCart();
  await loadScanLog();
}

async function loadProducts() {
  try {
    const res = await fetch('/api/products');
    if (!res.ok) throw new Error(res.statusText);
    products = await res.json();
    document.getElementById('productCount').textContent = `${products.length} products`;
    renderProducts();
  } catch (err) {
    document.getElementById('productGrid').innerHTML =
      '<div class="loading-state">Failed to load products. Is the server running?</div>';
  }
}

async function loadCart() {
  try {
    const res = await fetch('/api/cart');
    if (!res.ok) throw new Error(res.statusText);
    const data = await res.json();
    cart = data.items.map(i => ({
      ...i,
      emoji:    products.find(p => p.uid === i.uid)?.emoji || '🛒',
      category: products.find(p => p.uid === i.uid)?.category || ''
    }));
    renderCart();
  } catch (err) {
    console.error('Failed to load cart:', err);
  }
}

async function loadScanLog() {
  try {
    const res = await fetch('/api/scan-log');
    if (!res.ok) return;
    const data = await res.json();
    scanLog = data.slice(0, 10);
    renderActivity();
  } catch (err) {
    // ignore
  }
}

/* ── Clock ───────────────────────────────────────────── */
function startClock() {
  const tick = () => {
    document.getElementById('headerClock').textContent = new Date().toLocaleTimeString('en-IN');
  };
  tick();
  setInterval(tick, 1000);
}

function now() {
  return new Date().toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

/* ── Products ────────────────────────────────────────── */
function renderProducts() {
  const grid = document.getElementById('productGrid');
  grid.innerHTML = products.map(p => `
    <div class="product-card" id="pc-${p.uid}">
      <div class="product-check">✓</div>
      <div class="product-emoji">${p.emoji}</div>
      <div class="product-name">${p.name}</div>
      <div class="product-category">${p.category || ''}</div>
      <div class="product-price">₹${p.price}</div>
    </div>
  `).join('');
}

function highlightProduct(uid) {
  const el = document.getElementById(`pc-${uid}`);
  if (!el) return;
  el.classList.remove('scan-pulse');
  void el.offsetWidth;
  el.classList.add('in-cart', 'scan-pulse');
}

function clearHighlights() {
  document.querySelectorAll('.product-card.in-cart').forEach(el => {
    el.classList.remove('in-cart', 'scan-pulse');
  });
}

/* ── Cart ────────────────────────────────────────────── */
function renderCart() {
  const list  = document.getElementById('cartList');
  const count = document.getElementById('cartCount');
  const last  = document.getElementById('lastScan');
  const btn   = document.getElementById('checkoutBtn');

  count.textContent = cart.length;
  count.className = `badge cart-badge ${cart.length === 0 ? 'empty' : ''}`;
  btn.disabled = cart.length === 0;

  if (cart.length > 0) {
    const latest = cart[cart.length - 1];
    last.textContent = `Last: ${latest.emoji} ${latest.name} at ${latest.scanned_at}`;
  } else {
    last.textContent = 'No items scanned';
  }

  if (cart.length === 0) {
    list.innerHTML = `
      <div class="empty-state">
        <div class="empty-icon">🛒</div>
        <p class="empty-title">Your cart is empty</p>
        <p class="empty-hint">Scan an RFID tag to add a product</p>
      </div>`;
    updateBill(0);
    return;
  }

  list.innerHTML = cart.map((item, i) => `
    <div class="cart-item">
      <div class="cart-item-num">${i + 1}</div>
      <div class="cart-item-emoji">${item.emoji}</div>
      <div class="cart-item-info">
        <div class="cart-item-name">${item.name}</div>
        <div class="cart-item-meta">${item.category || ''} &middot; ${item.scanned_at}</div>
      </div>
      <div class="cart-item-price">₹${item.price}</div>
    </div>
  `).join('');

  const subtotal = cart.reduce((s, i) => s + i.price, 0);
  updateBill(subtotal);

  // Sync product highlights
  clearHighlights();
  cart.forEach(c => {
    const el = document.getElementById(`pc-${c.uid}`);
    if (el) el.classList.add('in-cart');
  });
}

function scrollCartToBottom() {
  const list = document.getElementById('cartList');
  requestAnimationFrame(() => { list.scrollTop = list.scrollHeight; });
}

function updateBill(subtotal) {
  const gst   = subtotal * TAX;
  const total = subtotal + gst;
  document.getElementById('subtotal').textContent   = `₹${subtotal.toFixed(2)}`;
  document.getElementById('gst').textContent        = `₹${gst.toFixed(2)}`;
  document.getElementById('grandTotal').textContent = `₹${total.toFixed(2)}`;
}

/* ── Activity Log ────────────────────────────────────── */
function addActivity(type, detail, time) {
  scanLog.unshift({ status: type, detail, timestamp: time });
  if (scanLog.length > 15) scanLog.pop();
  renderActivity();
}

function renderActivity() {
  const list = document.getElementById('activityList');
  const badge = document.getElementById('scanCountBadge');
  badge.textContent = `${scanLog.length} scans`;

  if (scanLog.length === 0) {
    list.innerHTML = '<div class="empty-activity">No scans yet</div>';
    return;
  }

  const iconMap = {
    added:     { icon: '+', cls: 'added' },
    duplicate: { icon: '=', cls: 'duplicate' },
    unknown:   { icon: '?', cls: 'unknown' },
    reset:     { icon: '↺', cls: 'reset' },
  };

  list.innerHTML = scanLog.map(s => {
    const m = iconMap[s.status] || iconMap.unknown;
    return `
      <div class="activity-item">
        <div class="activity-icon ${m.cls}">${m.icon}</div>
        <div class="activity-detail">${s.detail}</div>
        <div class="activity-time">${s.timestamp}</div>
      </div>`;
  }).join('');
}

/* ── Checkout ────────────────────────────────────────── */
function openCheckout() {
  if (cart.length === 0) return;

  const subtotal = cart.reduce((s, i) => s + i.price, 0);
  const gst      = subtotal * TAX;
  const total    = subtotal + gst;
  const date     = new Date();
  const dateStr  = date.toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' });
  const timeStr  = date.toLocaleTimeString('en-IN');
  const txnId    = 'TXN' + Date.now().toString(36).toUpperCase();

  document.getElementById('modalBody').innerHTML = `
    <div class="receipt-header">
      <div class="receipt-store">SmartMart</div>
      <div class="receipt-tagline">Smart Trolley System</div>
      <div class="receipt-info">${dateStr} &middot; ${timeStr}<br>Ref: ${txnId}</div>
    </div>

    <div class="receipt-items">
      ${cart.map((item, i) => `
        <div class="receipt-item">
          <span class="receipt-item-name">${i + 1}. ${item.emoji} ${item.name}</span>
          <span class="receipt-item-price">₹${item.price.toFixed(2)}</span>
        </div>
      `).join('')}
    </div>

    <div class="receipt-totals">
      <div class="receipt-row"><span>Subtotal (${cart.length} items)</span><span>₹${subtotal.toFixed(2)}</span></div>
      <div class="receipt-row"><span>GST @ 5%</span><span>₹${gst.toFixed(2)}</span></div>
      <div class="receipt-row grand"><span>Total</span><span>₹${total.toFixed(2)}</span></div>
    </div>

    <div class="receipt-footer">
      Thank you for shopping at SmartMart!<br>
      Powered by ESP32 + RFID
    </div>
  `;

  document.getElementById('modalOverlay').classList.add('open');
}

function closeCheckout() {
  document.getElementById('modalOverlay').classList.remove('open');
}

async function confirmCheckout() {
  closeCheckout();
  try {
    await fetch('/api/cart/reset', { method: 'POST' });
  } catch (err) {
    toast('Failed to process payment', 'error', '!');
    return;
  }
  cart = [];
  renderCart();
  clearHighlights();
  document.getElementById('successOverlay').classList.add('open');
}

function dismissSuccess() {
  document.getElementById('successOverlay').classList.remove('open');
}

/* ── Reset ───────────────────────────────────────────── */
async function resetCart() {
  if (cart.length === 0) return;
  if (!confirm('Clear the entire cart?')) return;
  try {
    await fetch('/api/cart/reset', { method: 'POST' });
  } catch (err) {
    toast('Failed to clear cart', 'error', '!');
  }
}

/* ── Status ──────────────────────────────────────────── */
function setStatus(online) {
  document.getElementById('statusDot').className = `status-dot ${online ? 'online' : 'offline'}`;
  document.getElementById('statusText').textContent = online ? 'Live' : 'Offline';
}

/* ── Toast ───────────────────────────────────────────── */
function toast(message, type = 'info', icon = '') {
  const container = document.getElementById('toastContainer');
  const el = document.createElement('div');
  el.className = `toast ${type}`;
  el.innerHTML = `${icon ? `<span class="toast-icon">${icon}</span>` : ''}${message}`;
  container.appendChild(el);
  setTimeout(() => el.remove(), 3200);
}

/* ── Start ───────────────────────────────────────────── */
document.addEventListener('DOMContentLoaded', init);
