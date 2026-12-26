<script>
	import { shell, filterState, tree, isFormulasView } from '$lib/filters.svelte.js';
	import { ui, currentUrl, navigateTo } from '$lib/core.svelte.js';
	import Icon from './Icon.svelte';

	const LONG_PRESS_MS = 500;
	const COMMIT_RATIO = 0.25;
	const FLICK_VELOCITY = 0.5;
	const FLICK_MIN_DISTANCE = 24;
	const RUBBER_BAND = 0.15;
	const ENGAGE_DISTANCE = 12;
	const KB_OPEN_PX = 150;
	const KB_SHUT_PX = 40;
	const INTERACTIVE = 'button, a, input, select, textarea, label';
	const view = $derived(isFormulasView(currentUrl().pathname) ? 'formulas' : 'quantities');
	const onCreate = $derived(currentUrl().pathname === '/create');
	const hasQ = $derived(currentUrl().searchParams.has('q'));
	const filterActive = $derived.by(() => {
		const dims = Object.values(filterState.dims).map((e) =>
			/^\d+$/.test(String(e.val == null ? '' : e.val).replace(/\s+/g, ''))
		);
		return (
			dims.some((v) => v) ||
			filterState.qty.length > 0 ||
			filterState.diffMin > 1 ||
			filterState.diffMax < 10
		);
	});
	const treeActive = $derived.by(() => {
		void tree.version;
		return tree.loaded && !tree.allRootNodesChecked();
	});

	let lpTimer = null;
	let pressedPill = null;
	function longPressAction(pill) {
		pill._longPressed = true;
		const kind = pill.getAttribute('data-pill');
		if (kind === 'filter') filterState.resetAll();
		else if (kind === 'tree') {
			tree.bulkCheck(true);
			filterState.apply();
		} else if (kind === 'search') {
			const url = new URL(currentUrl().href);
			url.searchParams.delete('q');
			navigateTo((isFormulasView(url.pathname) ? '/formulas' : '/quantities') + url.search);
			shell.exitSearch();
		}
	}
	function onDocPointerDown(e) {
		const pill = e.target.closest ? e.target.closest('[data-pill]') : null;
		if (!pill) return;
		pressedPill = pill;
		lpTimer = setTimeout(() => {
			if (pressedPill) longPressAction(pressedPill);
		}, LONG_PRESS_MS);
	}
	function endPress(cancelled) {
		if (lpTimer) {
			clearTimeout(lpTimer);
			lpTimer = null;
		}
		if (cancelled && pressedPill) pressedPill._longPressed = false;
		pressedPill = null;
	}
	function onDocClick(e) {
		const pill = e.target.closest ? e.target.closest('[data-pill]') : null;
		if (pill && pill._longPressed) {
			pill._longPressed = false;
			e.preventDefault();
			e.stopPropagation();
		}
	}

	let dragging = false;
	let sheetTarget = null;
	let engaged = false;
	let activePointerId = null;
	let startY = 0;
	let currentY = 0;
	let lastY = 0;
	let lastT = 0;
	let velocity = 0;
	function engage(sheet) {
		engaged = true;
		sheet.style.transition = 'none';
		sheet.classList.add('dragging');
	}
	function sheetDown(e) {
		if (dragging || (e.button !== undefined && e.button !== 0) || shell.bp !== 'mobile') return;
		const t = e.target;
		if (!t || !t.closest) return;
		const sheet = t.closest('.sidebar.left, .sidebar.right');
		if (!sheet || !sheet.classList.contains('open')) return;
		const onHandle = !!t.closest('.sheet-handle');
		if (!onHandle && t.closest(INTERACTIVE)) return;
		const scrollArea = sheet.querySelector('.sidebar-scroll');
		if (!onHandle && (!scrollArea || scrollArea.scrollTop !== 0)) return;
		dragging = true;
		sheetTarget = sheet;
		activePointerId = e.pointerId;
		startY = currentY = lastY = e.clientY;
		lastT = e.timeStamp;
		velocity = 0;
		engaged = false;
		if (onHandle) engage(sheet);
	}
	function sheetMove(e) {
		if (!dragging || !sheetTarget || e.pointerId !== activePointerId) return;
		const y = e.clientY;
		const dt = e.timeStamp - lastT;
		if (dt > 0) velocity = 0.6 * ((y - lastY) / dt) + 0.4 * velocity;
		lastY = y;
		lastT = e.timeStamp;
		currentY = y;
		const dy = y - startY;
		if (!engaged) {
			if (dy <= ENGAGE_DISTANCE) {
				if (dy < -ENGAGE_DISTANCE) {
					dragging = false;
					sheetTarget = null;
				}
				return;
			}
			engage(sheetTarget);
		}
		sheetTarget.style.transform = 'translateY(' + (dy > 0 ? dy : dy * RUBBER_BAND) + 'px)';
	}
	let settleCleanup = null;
	function settle(sheet, toY) {
		settleCleanup?.();
		sheet.style.transition = 'transform var(--dur-base) var(--ease-in-out)';
		sheet.style.transform = 'translateY(' + toY + 'px)';
		let done = false;
		let timer = null;
		const onEnd = (ev) => {
			if (ev.propertyName === 'transform') cleanup();
		};
		const cleanup = () => {
			if (done) return;
			done = true;
			clearTimeout(timer);
			sheet.removeEventListener('transitionend', onEnd);
			sheet.style.transition = '';
			sheet.style.transform = '';
			if (settleCleanup === cleanup) settleCleanup = null;
		};
		settleCleanup = cleanup;
		sheet.addEventListener('transitionend', onEnd);
		timer = setTimeout(cleanup, 400);
	}
	function sheetUp(cancelled, e) {
		if (!dragging || !sheetTarget) return;
		if (e && e.pointerId !== undefined && e.pointerId !== activePointerId) return;
		const sheet = sheetTarget;
		const side = sheet.id === 'sidebar-left' ? 'left' : 'right';
		const dy = Math.max(0, currentY - startY);
		const wasEngaged = engaged;
		dragging = false;
		sheetTarget = null;
		engaged = false;
		sheet.classList.remove('dragging');
		if (!wasEngaged) return;
		const committed =
			!cancelled &&
			(dy > (sheet.offsetHeight || 1) * COMMIT_RATIO ||
				(dy > FLICK_MIN_DISTANCE && velocity > FLICK_VELOCITY));
		if (committed) {
			if (navigator.vibrate) navigator.vibrate(10);
			settle(sheet, (sheet.offsetHeight || 1) + 32);
			shell.setSidebarOpen(side, false);
		} else {
			settle(sheet, 0);
		}
	}
	function sheetHandleKey(e) {
		const t = e.target && e.target.closest ? e.target.closest('.sheet-handle') : null;
		if (!t || (e.key !== 'Enter' && e.key !== ' ')) return;
		e.preventDefault();
		const sheet = t.closest('.sidebar.left, .sidebar.right');
		if (sheet) {
			shell.setSidebarOpen(sheet.id === 'sidebar-left' ? 'left' : 'right', false);
		}
	}
	let keyboardOpen = false;
	function onViewportResize() {
		try {
			if (!window.visualViewport || !shell.searchOpen) return;
			const input = document.querySelector('.topbar-search input[name="q"]');
			if (!(input && document.activeElement === input)) return;
			const gap = (window.innerHeight || 0) - window.visualViewport.height;
			if (gap > KB_OPEN_PX) {
				keyboardOpen = true;
				return;
			}
			if (keyboardOpen && gap < KB_SHUT_PX) {
				keyboardOpen = false;
				shell.exitSearch();
			}
		} catch {}
	}
	const onPointerUp = (e) => {
		endPress(false);
		sheetUp(false, e);
	};
	const onPointerCancel = (e) => {
		endPress(true);
		sheetUp(true, e);
	};
	$effect(() => {
		document.addEventListener('pointerdown', onDocPointerDown);
		document.addEventListener('pointerdown', sheetDown);
		document.addEventListener('click', onDocClick, true);
		window.addEventListener('pointermove', sheetMove);
		window.addEventListener('pointerup', onPointerUp);
		window.addEventListener('pointercancel', onPointerCancel);
		document.addEventListener('keydown', sheetHandleKey);
		if (window.visualViewport) {
			window.visualViewport.addEventListener('resize', onViewportResize);
		}
		return () => {
			endPress(true);
			settleCleanup?.();
			dragging = false;
			sheetTarget = null;
			engaged = false;
			document.removeEventListener('pointerdown', onDocPointerDown);
			document.removeEventListener('pointerdown', sheetDown);
			document.removeEventListener('click', onDocClick, true);
			window.removeEventListener('pointermove', sheetMove);
			window.removeEventListener('pointerup', onPointerUp);
			window.removeEventListener('pointercancel', onPointerCancel);
			document.removeEventListener('keydown', sheetHandleKey);
			if (window.visualViewport) {
				window.visualViewport.removeEventListener('resize', onViewportResize);
			}
		};
	});
</script>

<div class="mobile-dock" id="mobile-dock">
	<div class="dock-pill dock-split">
		<button
			class="dock-half{!onCreate && view === 'formulas' ? ' active' : ''}"
			data-dock-view="formulas"
			type="button"
			aria-label={ui('nav.formulas', 'Formulas')}
			onclick={() => shell.dockSetView('formulas')}
		>
			<Icon name="sigma" size={24} />
			<span class="dock-pill-label">{ui('nav.formulas', 'Formulas')}</span>
		</button>
		<button
			class="dock-half{!onCreate && view === 'quantities' ? ' active' : ''}"
			data-dock-view="quantities"
			type="button"
			aria-label={ui('nav.quantities', 'Quantities')}
			onclick={() => shell.dockSetView('quantities')}
		>
			<Icon name="weight" size={24} />
			<span class="dock-pill-label">{ui('nav.quantities', 'Quantities')}</span>
		</button>
	</div>
	<div class="dock-pill dock-split">
		<button
			class="dock-half{shell.leftOpen ? ' open' : ''}{filterActive ? ' active' : ''}"
			data-target="left"
			data-pill="filter"
			type="button"
			aria-label={ui('nav.filter', 'Filter')}
			onclick={() => shell.toggleSidebar('left')}
		>
			<Icon name="filter" size={24} />
			<span class="dock-pill-label">{ui('nav.filter', 'Filter')}</span>
		</button>
		<button
			class="dock-half{shell.rightOpen ? ' open' : ''}{treeActive ? ' active' : ''}"
			data-target="right"
			data-pill="tree"
			type="button"
			aria-label={ui('nav.tree', 'Tree')}
			onclick={() => shell.toggleSidebar('right')}
		>
			<Icon name="git-fork" size={24} />
			<span class="dock-pill-label">{ui('nav.tree', 'Tree')}</span>
		</button>
	</div>
	<button
		class="dock-pill{shell.searchOpen ? ' open' : ''}{hasQ ? ' active' : ''}"
		data-pill="search"
		type="button"
		aria-label={ui('search.title', 'Search')}
		onclick={() => shell.dockToggleSearch()}
	>
		<Icon name="search" size={24} />
		<span class="dock-pill-label">{ui('search.title', 'Search')}</span>
	</button>
</div>
