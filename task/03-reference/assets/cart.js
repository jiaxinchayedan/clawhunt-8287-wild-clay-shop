/* 野坯手作陶器 · 站点脚本：目录视图、购物车存储和四页的页面控制器。
   目录数据来自 assets/catalog.js（由 tools/gen_assets.py 生成），这里只读不改。 */
(function (root) {
  'use strict';

  var doc = root.document;
  var CATALOG = root.YP_CATALOG;
  var MAX_QTY = 20;
  var CART_KEY = 'yp.cart.v1';
  var SEQ_KEY = 'yp.order.seq.v1';

  /* ---------- 目录视图 ---------- */

  function money(cents) {
    var yuan = String(Math.floor(cents / 100)).replace(/\B(?=(\d{3})+(?!\d))/g, ',');
    var fen = String(cents % 100);
    return '¥' + yuan + '.' + (fen.length < 2 ? '0' + fen : fen);
  }

  function byId(id) {
    for (var i = 0; i < CATALOG.products.length; i++) {
      if (CATALOG.products[i].id === id) return CATALOG.products[i];
    }
    return null;
  }

  function specOf(product, glaze) {
    for (var i = 0; i < product.specs.length; i++) {
      if (product.specs[i].glaze === glaze) return product.specs[i];
    }
    return null;
  }

  function available(spec) {
    return spec.priceCents > 0;
  }

  /* 默认规格：第一个在售的；两个都售罄时取第一个。卡片主图和详情页用同一个口径 */
  function defaultSpec(product) {
    for (var i = 0; i < product.specs.length; i++) {
      if (available(product.specs[i])) return product.specs[i];
    }
    return product.specs[0];
  }

  function defaultIndex(product) {
    return product.specs.indexOf(defaultSpec(product));
  }

  function priceLabel(product) {
    var live = product.specs.filter(available).map(function (spec) { return spec.priceCents; });
    if (!live.length) return '已售罄';
    var low = Math.min.apply(null, live);
    var high = Math.max.apply(null, live);
    return low === high ? money(low) : money(low) + '–' + money(high);
  }

  function svgFor(product, glaze) {
    var colors = CATALOG.glazes[glaze];
    return CATALOG.shapes[product.shape]
      .replace(/@@BODY@@/g, colors.body)
      .replace(/@@LIGHT@@/g, colors.light)
      .replace(/@@DARK@@/g, colors.dark);
  }

  function imageURI(product, glaze) {
    return 'data:image/svg+xml;base64,' + root.btoa(svgFor(product, glaze));
  }

  /* ---------- DOM 小工具 ---------- */

  function el(tag, className, text) {
    var node = doc.createElement(tag);
    if (className) node.className = className;
    if (text != null) node.textContent = text;
    return node;
  }

  function dot(glaze) {
    var node = el('span', 'dot');
    node.style.backgroundColor = CATALOG.glazes[glaze].body;
    return node;
  }

  function param(name) {
    return new URLSearchParams(root.location.search).get(name);
  }

  function clampQty(value) {
    var qty = Math.floor(Number(value));
    if (!isFinite(qty)) qty = 1;
    return Math.min(MAX_QTY, Math.max(1, qty));
  }

  /* ---------- 购物车：存在 localStorage，金额一律整数分 ---------- */

  function readCart() {
    var items = [];
    try {
      var data = JSON.parse(root.localStorage.getItem(CART_KEY) || 'null');
      if (data && Array.isArray(data.items)) {
        data.items.forEach(function (it) {
          var product = byId(it && it.id);
          var spec = product && specOf(product, it.glaze);
          var qty = Math.floor(Number(it && it.qty));
          if (!spec || !available(spec) || !(qty >= 1)) return;
          if (items.some(function (x) { return x.id === product.id && x.glaze === spec.glaze; })) return;
          items.push({ id: product.id, glaze: spec.glaze, qty: Math.min(qty, MAX_QTY) });
        });
      }
    } catch (e) {
      /* 存储被禁用或内容损坏时按空购物车处理 */
    }
    return items;
  }

  function writeCart(items) {
    try {
      root.localStorage.setItem(CART_KEY, JSON.stringify({ v: 1, items: items }));
    } catch (e) {
      /* 存储被禁用时只在本次会话内有效 */
    }
  }

  var cart = {
    items: readCart,
    add: function (id, glaze, qty) {
      var items = readCart();
      var hit = null;
      items.forEach(function (it) { if (it.id === id && it.glaze === glaze) hit = it; });
      if (hit) hit.qty = Math.min(MAX_QTY, hit.qty + qty);
      else items.push({ id: id, glaze: glaze, qty: qty });
      writeCart(items);
    },
    setQty: function (id, glaze, qty) {
      var items = readCart().filter(function (it) {
        return !(it.id === id && it.glaze === glaze && qty <= 0);
      });
      items.forEach(function (it) {
        if (it.id === id && it.glaze === glaze) it.qty = Math.min(MAX_QTY, qty);
      });
      writeCart(items);
    },
    clear: function () {
      writeCart([]);
    },
    count: function () {
      return readCart().reduce(function (sum, it) { return sum + it.qty; }, 0);
    },
    totalCents: function () {
      return readCart().reduce(function (sum, it) {
        return sum + specOf(byId(it.id), it.glaze).priceCents * it.qty;
      }, 0);
    }
  };

  /* 订单号：YP- + 序号，序号至少 6 位（不足补零，超过 6 位不截断），存在 localStorage 里递增，不读系统时间 */
  function nextOrderNo() {
    var seq = 0;
    try {
      seq = Math.floor(Number(root.localStorage.getItem(SEQ_KEY))) || 0;
      root.localStorage.setItem(SEQ_KEY, String(seq + 1));
    } catch (e) {
      /* 存储被禁用时退回到从 1 开始 */
    }
    var digits = String(seq + 1);
    while (digits.length < 6) digits = '0' + digits;
    return 'YP-' + digits;
  }

  function renderBadge() {
    var node = doc.getElementById('cart-count');
    if (node) node.textContent = String(cart.count());
  }

  /* ---------- 首页 ---------- */

  function initIndex() {
    var list = doc.getElementById('product-list');
    var rail = doc.getElementById('category-list');
    var title = doc.getElementById('listing-title');
    var count = doc.getElementById('listing-count');
    var empty = doc.getElementById('listing-empty');
    var names = ['全部'].concat(CATALOG.categories);

    function card(product) {
      var href = 'product.html?id=' + product.id;
      var li = el('li', 'card');
      li.setAttribute('data-role', 'card');
      li.setAttribute('data-product', product.id);

      var media = el('a', 'card-media');
      media.href = href;
      media.tabIndex = -1;
      media.setAttribute('aria-hidden', 'true');
      var img = el('img');
      img.src = imageURI(product, defaultSpec(product).glaze);
      img.alt = '';
      img.width = 400;
      img.height = 300;
      media.appendChild(img);

      var body = el('div', 'card-body');
      var head = el('h3', 'card-name');
      var link = el('a', null, product.name);
      link.href = href;
      link.setAttribute('data-role', 'item-name');
      head.appendChild(link);
      var category = el('p', 'card-cat', product.category);
      category.setAttribute('data-role', 'aux');

      var glazes = el('ul', 'glaze-list');
      product.specs.forEach(function (spec) {
        var line = el('li', 'glaze-line');
        line.setAttribute('data-glaze', spec.glaze);
        line.setAttribute('data-soldout', String(!available(spec)));
        line.appendChild(dot(spec.glaze));
        var name = el('span', 'glaze-name', spec.glaze);
        name.setAttribute('data-role', 'aux');
        line.appendChild(name);
        if (!available(spec)) line.appendChild(el('span', 'soldout-tag', '售罄'));
        glazes.appendChild(line);
      });

      var price = el('p', 'card-price', priceLabel(product));
      price.setAttribute('data-role', 'price');

      body.appendChild(head);
      body.appendChild(category);
      body.appendChild(glazes);
      body.appendChild(price);
      li.appendChild(media);
      li.appendChild(body);
      return li;
    }

    function select(category, remember) {
      Array.prototype.forEach.call(rail.querySelectorAll('.rail-item'), function (btn) {
        btn.setAttribute('aria-pressed', String(btn.getAttribute('data-category') === category));
      });
      var items = CATALOG.products.filter(function (p) {
        return category === '全部' || p.category === category;
      });
      list.textContent = '';
      items.forEach(function (p) { list.appendChild(card(p)); });
      title.textContent = category === '全部' ? '全部商品' : category;
      count.textContent = items.length + ' 件';
      empty.hidden = items.length > 0;
      if (remember) {
        try {
          root.history.replaceState(null, '', category === '全部' ? root.location.pathname : '?category=' + encodeURIComponent(category));
        } catch (e) {
          /* file:// 下不允许改地址栏时就不改，筛选结果不受影响 */
        }
      }
    }

    names.forEach(function (name) {
      var total = CATALOG.products.filter(function (p) { return name === '全部' || p.category === name; }).length;
      var li = el('li');
      var btn = el('button', 'rail-item');
      btn.type = 'button';
      btn.setAttribute('data-category', name);
      btn.appendChild(el('span', 'rail-name', name));
      btn.appendChild(el('span', 'rail-count', String(total)));
      li.appendChild(btn);
      rail.appendChild(li);
    });

    rail.addEventListener('click', function (e) {
      var btn = e.target.closest('.rail-item');
      if (btn) select(btn.getAttribute('data-category'), true);
    });

    var wanted = param('category');
    select(CATALOG.categories.indexOf(wanted) >= 0 ? wanted : '全部', false);
  }

  /* ---------- 商品详情 ---------- */

  function initProduct() {
    var product = byId(param('id'));
    var missing = doc.getElementById('product-missing');
    var wrap = doc.getElementById('product');
    if (!product) {
      doc.getElementById('crumb').hidden = true;
      missing.hidden = false;
      return;
    }
    wrap.hidden = false;

    var price = doc.getElementById('p-price');
    var glazeName = doc.getElementById('p-glaze');
    var image = doc.getElementById('p-image');
    var addBtn = doc.getElementById('add-cart');
    var tip = doc.getElementById('tip');
    var qtyInput = doc.getElementById('qty');
    var dec = doc.getElementById('qty-dec');
    var inc = doc.getElementById('qty-inc');
    var options = doc.getElementById('glaze-options');
    var current = defaultIndex(product);

    doc.getElementById('crumb-cat').textContent = product.category;
    doc.getElementById('crumb-cat').href = 'index.html?category=' + encodeURIComponent(product.category);
    doc.getElementById('crumb-name').textContent = product.name;
    doc.getElementById('p-cat').textContent = product.category;
    doc.getElementById('p-name').textContent = product.name;

    product.specs.forEach(function (spec, index) {
      var label = el('label', 'glaze-option');
      label.setAttribute('data-glaze', spec.glaze);
      label.setAttribute('data-soldout', String(!available(spec)));
      var radio = el('input');
      radio.type = 'radio';
      radio.name = 'glaze';
      radio.value = String(index);
      label.appendChild(radio);
      label.appendChild(dot(spec.glaze));
      label.appendChild(el('span', 'glaze-name', spec.glaze));
      label.appendChild(el('span', 'glaze-price', available(spec) ? money(spec.priceCents) : '已售罄'));
      options.appendChild(label);
    });

    function select(index) {
      var spec = product.specs[index];
      var soldOut = !available(spec);
      current = index;
      Array.prototype.forEach.call(options.children, function (label, i) {
        label.classList.toggle('is-selected', i === index);
        label.querySelector('input').checked = i === index;
      });
      price.textContent = soldOut ? '已售罄' : money(spec.priceCents);
      glazeName.textContent = spec.glaze;
      image.src = imageURI(product, spec.glaze);
      image.alt = product.name + ' · ' + spec.glaze;
      addBtn.disabled = soldOut;
      addBtn.textContent = soldOut ? '已售罄' : '加入购物车';
      tip.textContent = '';
    }

    function syncQty() {
      var qty = clampQty(qtyInput.value);
      qtyInput.value = String(qty);
      dec.disabled = qty <= 1;
      inc.disabled = qty >= MAX_QTY;
      return qty;
    }

    options.addEventListener('change', function (e) {
      if (e.target.name === 'glaze') select(Number(e.target.value));
    });
    dec.addEventListener('click', function () {
      qtyInput.value = String(clampQty(qtyInput.value) - 1);
      syncQty();
    });
    inc.addEventListener('click', function () {
      qtyInput.value = String(clampQty(qtyInput.value) + 1);
      syncQty();
    });
    qtyInput.addEventListener('change', syncQty);

    addBtn.addEventListener('click', function () {
      var spec = product.specs[current];
      if (!available(spec)) return;
      var qty = syncQty();
      cart.add(product.id, spec.glaze, qty);
      renderBadge();
      tip.textContent = '已加入购物车：' + product.name + ' · ' + spec.glaze + ' × ' + qty;
      var link = el('a', null, '去购物车');
      link.href = 'cart.html';
      tip.appendChild(link);
    });

    var wanted = param('glaze');
    var wantedIndex = -1;
    product.specs.forEach(function (spec, i) {
      if (spec.glaze === wanted && available(spec)) wantedIndex = i;
    });
    select(wantedIndex >= 0 ? wantedIndex : defaultIndex(product));
    syncQty();
  }

  /* ---------- 购物车 ---------- */

  function initCart() {
    var list = doc.getElementById('cart-list');
    var filled = doc.getElementById('cart-filled');
    var empty = doc.getElementById('cart-empty');
    var total = doc.getElementById('cart-total');

    function lineCents(item) {
      return specOf(byId(item.id), item.glaze).priceCents * item.qty;
    }

    function syncRow(row, item) {
      row.querySelector('.qty-input').value = String(item.qty);
      row.querySelector('.cart-sub').textContent = money(lineCents(item));
      row.querySelector('.step-btn[data-action="inc"]').disabled = item.qty >= MAX_QTY;
    }

    function buildRow(item) {
      var product = byId(item.id);
      var href = 'product.html?id=' + product.id + '&glaze=' + encodeURIComponent(item.glaze);
      var li = el('li', 'cart-row');
      li.setAttribute('data-role', 'card');
      li.setAttribute('data-id', item.id);
      li.setAttribute('data-glaze', item.glaze);

      var media = el('a', 'cart-media');
      media.href = href;
      media.tabIndex = -1;
      media.setAttribute('aria-hidden', 'true');
      var img = el('img');
      img.src = imageURI(product, item.glaze);
      img.alt = '';
      img.width = 400;
      img.height = 300;
      media.appendChild(img);

      var info = el('div', 'cart-info');
      var head = el('h2', 'cart-name');
      var link = el('a', null, product.name);
      link.href = href;
      link.setAttribute('data-role', 'item-name');
      head.appendChild(link);
      var glaze = el('p', 'cart-glaze');
      glaze.setAttribute('data-role', 'aux');
      glaze.appendChild(dot(item.glaze));
      glaze.appendChild(el('span', null, item.glaze));
      var unit = el('p', 'cart-unit', '单价 ' + money(specOf(product, item.glaze).priceCents));
      unit.setAttribute('data-role', 'aux');
      info.appendChild(head);
      info.appendChild(glaze);
      info.appendChild(unit);

      var stepper = el('div', 'stepper');
      stepper.setAttribute('role', 'group');
      stepper.setAttribute('aria-label', product.name + ' · ' + item.glaze + ' 的数量');
      var dec = el('button', 'step-btn', '−');
      dec.type = 'button';
      dec.setAttribute('data-action', 'dec');
      dec.setAttribute('aria-label', '减少数量');
      var input = el('input', 'qty-input');
      input.type = 'number';
      input.min = '1';
      input.max = String(MAX_QTY);
      input.step = '1';
      input.setAttribute('aria-label', '数量');
      var inc = el('button', 'step-btn', '+');
      inc.type = 'button';
      inc.setAttribute('data-action', 'inc');
      inc.setAttribute('aria-label', '增加数量');
      stepper.appendChild(dec);
      stepper.appendChild(input);
      stepper.appendChild(inc);

      var sub = el('p', 'cart-sub');
      sub.setAttribute('data-role', 'price');
      var remove = el('button', 'link-btn', '删除');
      remove.type = 'button';
      remove.setAttribute('data-action', 'remove');

      li.appendChild(media);
      li.appendChild(info);
      li.appendChild(stepper);
      li.appendChild(sub);
      li.appendChild(remove);
      syncRow(li, item);
      return li;
    }

    function render() {
      var items = cart.items();
      list.textContent = '';
      items.forEach(function (it) { list.appendChild(buildRow(it)); });
      filled.hidden = items.length === 0;
      empty.hidden = items.length > 0;
      total.textContent = money(cart.totalCents());
    }

    function itemOf(row) {
      return { id: row.getAttribute('data-id'), glaze: row.getAttribute('data-glaze') };
    }

    function removeRow(row) {
      /* 移除时数量框还聚焦着，失焦会再触发一次 change；同一行只处理一次，不然会重复移除 */
      if (row.getAttribute('data-removing') === '1') return;
      row.setAttribute('data-removing', '1');
      var key = itemOf(row);
      var next = row.nextElementSibling || row.previousElementSibling;
      cart.setQty(key.id, key.glaze, 0);
      row.remove();
      renderBadge();
      total.textContent = money(cart.totalCents());
      if (cart.items().length === 0) {
        render();
        empty.querySelector('a').focus();
      } else if (next) {
        next.querySelector('.step-btn').focus();
      }
    }

    list.addEventListener('click', function (e) {
      var btn = e.target.closest('button[data-action]');
      if (!btn) return;
      var row = btn.closest('.cart-row');
      var key = itemOf(row);
      var action = btn.getAttribute('data-action');
      if (action === 'remove') {
        removeRow(row);
        return;
      }
      var item = cart.items().filter(function (it) { return it.id === key.id && it.glaze === key.glaze; })[0];
      var qty = item.qty + (action === 'inc' ? 1 : -1);
      if (qty <= 0) {
        removeRow(row);
        return;
      }
      cart.setQty(key.id, key.glaze, qty);
      /* 原地改这一行而不是整表重画，键盘焦点不会丢 */
      syncRow(row, { id: key.id, glaze: key.glaze, qty: qty });
      total.textContent = money(cart.totalCents());
      renderBadge();
    });

    list.addEventListener('change', function (e) {
      if (!e.target.classList.contains('qty-input')) return;
      var row = e.target.closest('.cart-row');
      var key = itemOf(row);
      var raw = e.target.value.trim();
      var typed = raw === '' ? NaN : Math.floor(Number(raw));
      /* 填 0 或小于 1 的数：和「−」调到 0 一样移除这一行 */
      if (isFinite(typed) && typed < 1) {
        removeRow(row);
        return;
      }
      var current = cart.items().filter(function (it) { return it.id === key.id && it.glaze === key.glaze; })[0];
      /* 空或非数字：恢复成这一行原来的数量 */
      var qty = isFinite(typed) ? Math.min(MAX_QTY, typed) : current.qty;
      cart.setQty(key.id, key.glaze, qty);
      syncRow(row, { id: key.id, glaze: key.glaze, qty: qty });
      total.textContent = money(cart.totalCents());
      renderBadge();
    });

    render();
  }

  /* ---------- 结算 ---------- */

  function initCheckout() {
    var checkout = doc.getElementById('checkout');
    var empty = doc.getElementById('checkout-empty');
    var summaryList = doc.getElementById('summary-list');
    var summaryTotal = doc.getElementById('summary-total');
    var summaryTotalRow = doc.getElementById('summary-total-row');
    var summaryEmpty = doc.getElementById('summary-empty');
    var form = doc.getElementById('checkout-form');
    var formPanel = doc.getElementById('form-panel');
    var confirmPanel = doc.getElementById('confirm-panel');
    var keys = ['name', 'phone', 'address'];
    var fields = {};

    keys.forEach(function (key) {
      fields[key] = {
        input: doc.getElementById('f-' + key),
        error: doc.getElementById('f-' + key + '-err')
      };
    });

    function summaryItem(item) {
      var product = byId(item.id);
      var li = el('li');
      li.appendChild(el('span', 'summary-name', product.name + ' · ' + item.glaze));
      li.appendChild(el('span', 'summary-qty', '× ' + item.qty));
      li.appendChild(el('span', 'summary-amount', money(specOf(product, item.glaze).priceCents * item.qty)));
      return li;
    }

    function renderSummary() {
      var items = cart.items();
      summaryList.textContent = '';
      items.forEach(function (it) { summaryList.appendChild(summaryItem(it)); });
      summaryTotal.textContent = money(cart.totalCents());
      /* 购物车清空后左栏不再留一个 ¥0.00 的合计，免得和右栏的订单合计打架 */
      summaryTotalRow.hidden = items.length === 0;
      summaryEmpty.hidden = items.length > 0;
      return items;
    }

    function validate(values) {
      var errors = {};
      var name = Array.from(values.name.trim()).length;
      var phone = values.phone.trim();
      var address = Array.from(values.address.trim()).length;
      if (name < 2 || name > 16) errors.name = '姓名需 2–16 个字符';
      if (!/^1[3-9]\d{9}$/.test(phone)) errors.phone = '手机号需 11 位数字，以 1 开头，第二位为 3–9';
      if (address < 6 || address > 60) errors.address = '收货地址需 6–60 个字符';
      return errors;
    }

    function showErrors(errors) {
      keys.forEach(function (key) {
        fields[key].error.textContent = errors[key] || '';
        if (errors[key]) fields[key].input.setAttribute('aria-invalid', 'true');
        else fields[key].input.removeAttribute('aria-invalid');
      });
    }

    function showConfirmation(order) {
      doc.getElementById('order-no').textContent = order.no;
      doc.getElementById('ship-name').textContent = order.name;
      doc.getElementById('ship-phone').textContent = order.phone;
      doc.getElementById('ship-address').textContent = order.address;
      var list = doc.getElementById('confirm-list');
      list.textContent = '';
      order.items.forEach(function (it) { list.appendChild(summaryItem(it)); });
      doc.getElementById('confirm-total').textContent = money(order.total);
      formPanel.hidden = true;
      confirmPanel.hidden = false;
      doc.getElementById('confirm-title').focus();
    }

    form.addEventListener('submit', function (e) {
      e.preventDefault();
      submitted = true;
      var values = {};
      keys.forEach(function (key) { values[key] = fields[key].input.value; });
      var errors = validate(values);
      showErrors(errors);
      var first = keys.filter(function (key) { return errors[key]; })[0];
      if (first) {
        fields[first].input.focus();
        return;
      }
      var order = {
        no: nextOrderNo(),
        name: values.name.trim(),
        phone: values.phone.trim(),
        address: values.address.trim(),
        items: cart.items(),
        total: cart.totalCents()
      };
      cart.clear();
      renderBadge();
      renderSummary();
      showConfirmation(order);
    });

    /* 提交过一次之后，边改边清掉已经改对的字段的错误提示 */
    var submitted = false;
    form.addEventListener('input', function (e) {
      if (!submitted) return;
      var values = {};
      keys.forEach(function (key) { values[key] = fields[key].input.value; });
      var errors = validate(values);
      var key = keys.filter(function (k) { return fields[k].input === e.target; })[0];
      if (key) {
        fields[key].error.textContent = errors[key] || '';
        if (errors[key]) fields[key].input.setAttribute('aria-invalid', 'true');
        else fields[key].input.removeAttribute('aria-invalid');
      }
    });

    if (renderSummary().length === 0) {
      checkout.hidden = true;
      empty.hidden = false;
    }
  }

  /* ---------- 启动 ---------- */

  var pages = { index: initIndex, product: initProduct, cart: initCart, checkout: initCheckout };

  function boot() {
    renderBadge();
    var init = pages[doc.body.getAttribute('data-page')];
    if (init) init();
  }

  if (doc.readyState === 'loading') doc.addEventListener('DOMContentLoaded', boot);
  else boot();

  root.YP = { money: money, MAX_QTY: MAX_QTY, imageURI: imageURI };
})(window);
