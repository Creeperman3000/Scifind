/** Measure base font size once per element, caching it in a data attribute. */
function baseSize(el) {
	let b = parseFloat(el.dataset.baseFs);
	if (!b) {
		b = parseFloat(getComputedStyle(el).fontSize) || 16;
		el.dataset.baseFs = b;
	}
	return b;
}

const curSize = (el) => parseFloat(el.style.fontSize) || baseSize(el);

function quantScale(r) {
	if (!(r > 0)) return 1;
	if (r >= 1.5) return 1.5;
	if (r < 0.55) return r;
	const tiers = [0.55, 0.7, 0.85, 1.0, 1.15, 1.3];
	for (let i = tiers.length - 1; i >= 0; i--) if (r >= tiers[i]) return tiers[i];
	return r;
}

const availableHeight = (card, nm, padV, nmGap) =>
	card.clientHeight - padV - (nm ? nm.offsetHeight + nmGap : 0);

/** Shrink overflowing preview cards in rounds, then grow cards that have room. */
export function fitCards(root) {
	let dirty = Array.prototype.slice.call(root.querySelectorAll('.pcard'));
	let padV = 0;
	let nmGap = 0;
	const probe = root.querySelector('.pcard');
	if (probe) {
		const pcs = getComputedStyle(probe);
		padV = (parseFloat(pcs.paddingTop) || 0) + (parseFloat(pcs.paddingBottom) || 0);
		const pnm = probe.querySelector('.pcard-name') || root.querySelector('.pcard-name');
		if (pnm) nmGap = parseFloat(getComputedStyle(pnm).marginTop) || 0;
	}
	for (let round = 0; round < 8 && dirty.length; round++) {
		const next = [];
		const rest = [];
		const shrink = (el, ratio) => {
			const cur = curSize(el);
			const px = Math.max(0.2, cur * ratio);
			if (px < cur - 0.1) {
				next.push([el, px]);
				return true;
			}
			return false;
		};
		dirty.forEach((card) => {
			const eq = card.querySelector('.pcard-eq');
			const nm = card.querySelector('.pcard-name');
			let hit = false;
			if (eq) {
				const k = eq.querySelector('.katex');
				const tW = Math.max(k ? k.getBoundingClientRect().width : 0, eq.scrollWidth);
				const tH = k ? k.getBoundingClientRect().height : eq.scrollHeight;
				const aH = availableHeight(card, nm, padV, nmGap);
				const r = Math.min(
					eq.clientWidth / Math.max(tW, 0.01),
					aH / Math.max(tH, 0.01)
				);
				if (r < 0.995 && shrink(eq, r)) hit = true;
			}
			if (
				nm &&
				nm.scrollHeight > nm.clientHeight + 1 &&
				shrink(nm, nm.clientHeight / nm.scrollHeight)
			) {
				hit = true;
			}
			if (
				!hit &&
				eq &&
				card.scrollHeight > card.clientHeight + 1 &&
				shrink(eq, card.clientHeight / card.scrollHeight)
			) {
				hit = true;
			}
			if (hit) rest.push(card);
		});
		if (!next.length) break;
		next.forEach(([el, px]) => (el.style.fontSize = px + 'px'));
		dirty = rest;
	}
	root.querySelectorAll('.pcard').forEach((card) => {
		const eq = card.querySelector('.pcard-eq');
		const nm = card.querySelector('.pcard-name:not(.pcard-name-back)');
		if (!eq) return;
		const base = baseSize(eq);
		const cur = curSize(eq);
		if (!base) return;
		const k = eq.querySelector('.katex');
		const tW = k ? k.getBoundingClientRect().width : eq.scrollWidth;
		const tH = k ? k.getBoundingClientRect().height : eq.scrollHeight;
		const aH = availableHeight(card, nm, padV, nmGap);
		if (eq.clientWidth <= 0 || aH <= 0 || tW <= 0 || tH <= 0) return;
		if (card.scrollHeight > card.clientHeight + 1 || eq.scrollWidth > eq.clientWidth + 1) {
			return;
		}
		const rCur = Math.min(eq.clientWidth / tW, aH / tH);
		if (rCur < 1.05) return;
		const sNew = quantScale(Math.min(rCur * (cur / base), 1.5));
		if (sNew > cur / base + 0.01) eq.style.fontSize = base * sNew + 'px';
	});
}

export function resetCardSizes(root) {
	root.querySelectorAll('.pcard-eq, .pcard-name').forEach((el) => {
		el.style.fontSize = '';
		delete el.dataset.baseFs;
	});
}

/** Scale a page down to fit the preview pane; return 1 when no meaningful zoom is needed. */
export function fitZoomFor(pv) {
	const first = pv.querySelector('.pview-page');
	const zEl = pv.querySelector('.pview-zoom');
	if (!first || !zEl || !('zoom' in zEl.style)) return 1;
	const cs = getComputedStyle(pv);
	const avail =
		pv.clientWidth -
		(parseFloat(cs.paddingLeft) || 0) -
		(parseFloat(cs.paddingRight) || 0);
	const z = avail / first.offsetWidth;
	return isFinite(z) && z > 0 && z < 4 && Math.abs(z - 1) > 0.01 ? z : 1;
}

export function applyPreviewZoom(el, fit, zoom) {
	if (!el || !('zoom' in el.style)) return;
	const z = fit * zoom;
	el.style.zoom = Math.abs(z - 1) > 0.01 ? z : '';
}
