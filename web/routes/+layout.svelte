<script>
	import { beforeNavigate, afterNavigate } from '$app/navigation';
	import { page } from '$app/state';
	import { untrack } from 'svelte';
	import {
		bootstrapReady,
		isBootstrapLoaded,
		ui,
		watchAppearance,
		toasts,
		resetUrlOverride,
		currentUrl,
		bootstrap
	} from '$lib/core.svelte.js';
	import { shell, filterState, tree } from '$lib/filters.svelte.js';
	import { shortcuts, SHORTCUT_SECTIONS, closeShortcuts } from '$lib/shortcuts.svelte.js';
	import { selection } from '$lib/selection.svelte.js';
	import Topbar from '$components/Topbar.svelte';
	import FilterSidebar from '$components/FilterSidebar.svelte';
	import TreeSidebar from '$components/TreeSidebar.svelte';
	import CreateSidebar from '$components/CreateSidebar.svelte';
	import MobileDock from '$components/MobileDock.svelte';
	import PrintDialog from '$components/PrintDialog.svelte';
	import PrintEditModal from '$components/PrintEditModal.svelte';
	import Icon from '$components/Icon.svelte';
	import '$styles/app.css';

	const SHORTCUT_PENDING = [
		'shortcut-pending fixed inset-x-0 bottom-0 z-[250] flex-wrap items-center',
		'justify-center gap-x-5 gap-y-2 border-t border-border bg-bg px-6 pt-3',
		'pb-[calc(12px+env(safe-area-inset-bottom))] text-center text-sm shadow-lg'
	].join(' ');
	const MODAL_CONTENT = [
		'modal-content relative flex h-auto max-h-[90vh] w-full max-w-[900px]',
		'flex-col overflow-y-auto rounded-xl border border-border bg-bg p-7 shadow-lg'
	].join(' ');
	const SHORTCUTS_CLOSE = [
		'formula-copy-btn absolute top-3 right-3 inline-flex h-8 w-8 cursor-pointer',
		'items-center justify-center rounded-md border-0 bg-bg-tertiary',
		'text-text hover:bg-border'
	].join(' ');
	const TOAST = [
		'toast flex max-w-[calc(100vw-40px)] animate-toast-in items-center gap-2',
		'rounded-lg px-5 py-3 text-md text-on-accent shadow-lg',
		'[overflow-wrap:anywhere]'
	].join(' ');
	const SHORTCUT_HEAD = [
		'm-0 mb-0 text-[1rem] tracking-[0.05em] text-text-secondary'
	].join(' ');

	let { children } = $props();
	let ready = $state(false);
	bootstrapReady()
		.then(() => (ready = true))
		.catch(() => (ready = true));
	shell.init();
	shortcuts.install();

	const closeBothSidebars = () => {
		shell.closeSidebar('left');
		shell.closeSidebar('right');
	};
	function onBackdropClick() {
		closeBothSidebars();
	}
	function onBackdropKeydown(e) {
		if (e.key === 'Escape' || e.key === 'Enter') closeBothSidebars();
	}

	$effect(() => watchAppearance());
	function setMeta(name, content) {
		let el = document.head.querySelector(`meta[name="${name}"]`);
		if (!el) {
			el = document.createElement('meta');
			el.setAttribute('name', name);
			document.head.appendChild(el);
		}
		el.setAttribute('content', content || '');
	}
	$effect(() => {
		const d = bootstrap();
		if (!d) return;
		document.documentElement.lang = (d.locale || 'en')
			.replace('en-us', 'en-US')
			.replace('_', '-');
		setMeta('description', d.seo_description);
		setMeta('keywords', d.seo_keywords);
	});

	beforeNavigate((nav) => {
		resetUrlOverride();
		shortcuts.setPending(null);
		if (
			nav.from &&
			nav.from.url?.pathname === '/create' &&
			nav.to &&
			nav.to.url?.pathname !== '/create'
		) {
			tree.setRadio(null);
		}
	});
	afterNavigate(() => {
		if (shortcuts.treeActive) shortcuts.exitTreeMode(false);
		collectOverflowTargets();
		updateOverflowPadding();
	});

	$effect(() => {
		void page.url;
		void isBootstrapLoaded();
		const url = currentUrl();
		untrack(() => {
			selection.syncFromUrl();
			filterState.initFromUrl(url);
			if (url.pathname === '/create') {
				if (!tree.loaded) tree.load();
			} else if (!tree.loaded) tree.load();
			else tree.restoreFromUrl(url);
		});
	});
	$effect(() => {
		document.body.classList.toggle('selecting', selection.isSelectMode());
	});

	let leftEl = $state(null);
	let rightEl = $state(null);
	function syncSidebarState(el, side) {
		if (!el) return;
		const open = shell.isOpen(side);
		const isOverlay = shell.isOverlay(side);
		const isCollapsible = shell.isCollapsible(side);
		el.setAttribute('data-open', open ? '1' : '0');
		el.classList.toggle('collapsed', isCollapsible && !open);
		el.classList.toggle('open', isOverlay && open);
	}
	$effect(() => {
		void shell.bp;
		syncSidebarState(leftEl, 'left');
		syncSidebarState(rightEl, 'right');
	});

	function updateOverflowPadding() {
		document.querySelectorAll('.sidebar-scroll').forEach((el) => {
			const inner = el.querySelector('.sidebar-inner');
			if (!inner) return;
			const extraPad = parseFloat(getComputedStyle(inner).paddingBottom) || 0;
			el.classList.toggle('no-overflow', inner.scrollHeight - extraPad <= el.clientHeight);
		});
		const main = document.querySelector('.main');
		if (!main) return;
		const spacer = main.classList.contains('no-overflow')
			? 0
			: parseFloat(getComputedStyle(main, '::after').height) || 0;
		main.classList.toggle('no-overflow', main.scrollHeight - spacer <= main.clientHeight);
	}
	let overflowRo = null;
	function collectOverflowTargets() {
		if (overflowRo) overflowRo.disconnect();
		if (typeof ResizeObserver === 'undefined') return;
		overflowRo = new ResizeObserver(() => updateOverflowPadding());
		document
			.querySelectorAll('.main-inner, .sidebar-inner')
			.forEach((el) => overflowRo.observe(el));
	}
	$effect(() => {
		collectOverflowTargets();
		window.addEventListener('resize', updateOverflowPadding);
		return () => {
			overflowRo?.disconnect();
			window.removeEventListener('resize', updateOverflowPadding);
		};
	});

	let resizing = $state(false);
	let resizeSide = null;
	let startX = 0;
	let startWidth = 0;
	function onResizeDown(side, e) {
		if (e.button !== 0) return;
		resizing = true;
		resizeSide = side;
		startX = e.clientX;
		startWidth = e.currentTarget.closest('.sidebar').getBoundingClientRect().width;
		document.body.style.cursor = 'col-resize';
		document.body.style.userSelect = 'none';
	}
	function setSidebarWidth(side, w) {
		const sb = document.getElementById('sidebar-' + side);
		if (!sb) return;
		sb.style.width = w + 'px';
		sb.style.transition = 'none';
		const inner = sb.querySelector('.sidebar-inner');
		if (inner) inner.style.width = w + 'px';
	}
	function onResizeMove(e) {
		if (!resizing) return;
		const delta = resizeSide === 'left' ? e.clientX - startX : startX - e.clientX;
		setSidebarWidth(resizeSide, Math.max(180, Math.min(500, startWidth + delta)));
	}
	function onResizeUp() {
		if (!resizing) return;
		resizing = false;
		resizeSide = null;
		document.body.style.cursor = '';
		document.body.style.userSelect = '';
		document.querySelectorAll('.sidebar').forEach((s) => (s.style.transition = ''));
		updateOverflowPadding();
	}
	function onResizeDbl(side, e) {
		const sb = e.currentTarget.closest('.sidebar');
		if (!sb) return;
		sb.style.width = '';
		sb.style.transition = '';
		const inner = sb.querySelector('.sidebar-inner');
		if (inner) inner.style.width = '';
	}
	function onResizeKey(side, e) {
		let step = 0;
		if (e.key === 'ArrowLeft') step = side === 'left' ? -16 : 16;
		else if (e.key === 'ArrowRight') step = side === 'left' ? 16 : -16;
		else return;
		e.preventDefault();
		const sb = document.getElementById('sidebar-' + side);
		if (!sb) return;
		setSidebarWidth(side, Math.max(180, Math.min(500, sb.getBoundingClientRect().width + step)));
		updateOverflowPadding();
	}

	let pendingEl = $state(null);
	let pendingResyncTimer = null;
	const resyncPill = () => shortcuts.registerPill(pendingEl);
	function resyncPillSoon() {
		clearTimeout(pendingResyncTimer);
		pendingResyncTimer = setTimeout(resyncPill, 260);
	}
	$effect(() => {
		shortcuts.registerPill(pendingEl);
		resyncPillSoon();
		return () => clearTimeout(pendingResyncTimer);
	});
	$effect(() => {
		if (!pendingEl) return;
		const mo = new MutationObserver(() => {
			if (!shortcuts.pending) return;
			resyncPill();
			resyncPillSoon();
		});
		for (const id of ['sidebar-left', 'sidebar-right']) {
			const sb = document.getElementById(id);
			if (sb) mo.observe(sb, { attributes: true, attributeFilter: ['class', 'style'] });
		}
		return () => {
			mo.disconnect();
			clearTimeout(pendingResyncTimer);
		};
	});
	$effect(() => () => shortcuts.registerPill(null));
	const keyHtml = (key) =>
		String(key)
			.split('/')
			.map((part) => '<kbd>' + part + '</kbd>')
			.join('/');

	let shortcutsEl = $state(null);
	let shortcutsCloseBtn = $state(null);
	const onShortcutsOverlayClick = (e) => {
		if (e.target === shortcutsEl) closeShortcuts();
	};
	function onShortcutsKeydown(e) {
		if (e.key === 'Escape') {
			e.stopPropagation();
			shortcuts.modalOpen = false;
		}
	}
	$effect(() => {
		if (shortcuts.modalOpen && shortcutsCloseBtn) shortcutsCloseBtn.focus();
	});
</script>

<svelte:window onmousemove={onResizeMove} onmouseup={onResizeUp} />

{#if ready}
	<Topbar />

	<div
		class="sidebar-backdrop"
		id="sidebar-backdrop"
		class:open={shell.backdropOpen()}
		role="button"
		tabindex="-1"
		aria-label={ui('tooltip.toggle_sidebar', 'Toggle sidebar')}
		onclick={onBackdropClick}
		onkeydown={onBackdropKeydown}
	></div>

	<div class="body-wrap" id="body-wrap">
		<div class="sidebar left" id="sidebar-left" bind:this={leftEl}>
			<div
				class="sidebar-resize left-edge"
				role="button"
				tabindex="0"
				aria-label={ui('tooltip.resize_sidebar', 'Resize sidebar')}
				onmousedown={(e) => onResizeDown('left', e)}
				ondblclick={(e) => onResizeDbl('left', e)}
				onkeydown={(e) => onResizeKey('left', e)}
			></div>
			<div class="sidebar-scroll">
				<div
					class="sheet-handle"
					role="button"
					tabindex="0"
					aria-label={ui('tooltip.drag_dismiss', 'Drag to dismiss')}
				></div>
				<div class="sidebar-inner" id="sidebar-left-inner">
					{#if page.url.pathname === '/create'}
						<CreateSidebar />
					{:else}
						<FilterSidebar />
					{/if}
				</div>
			</div>
		</div>

		<div class="main" id="main-content">
			<div class="main-inner">
				{@render children()}
			</div>
			<div
				class={SHORTCUT_PENDING}
				id="shortcut-pending"
				class:open={!!shortcuts.pending}
				bind:this={pendingEl}
				aria-hidden="true"
			>
				{#each shortcuts.options() as [key, label] (key)}
					<span class="pending-opt inline-flex items-center gap-1.5 leading-[1.5] whitespace-nowrap">
						{@html keyHtml(key)}
						{#if label} {label}{/if}
					</span>
				{/each}
			</div>
		</div>

		<div class="sidebar right" id="sidebar-right" bind:this={rightEl}>
			<div
				class="sidebar-resize right-edge"
				role="button"
				tabindex="0"
				aria-label={ui('tooltip.resize_sidebar', 'Resize sidebar')}
				onmousedown={(e) => onResizeDown('right', e)}
				ondblclick={(e) => onResizeDbl('right', e)}
				onkeydown={(e) => onResizeKey('right', e)}
			></div>
			<div class="sidebar-scroll">
				<div
					class="sheet-handle"
					role="button"
					tabindex="0"
					aria-label={ui('tooltip.drag_dismiss', 'Drag to dismiss')}
				></div>
				<div class="sidebar-inner" id="sidebar-right-inner">
					<TreeSidebar mode={page.url.pathname === '/create' ? 'radio' : 'checkbox'} />
				</div>
			</div>
		</div>
	</div>

	<div class="mobile-fade" id="mobile-fade"></div>
	<MobileDock />

	<div
		class="modal-overlay"
		id="shortcuts-modal"
		class:open={shortcuts.modalOpen}
		role="dialog"
		aria-modal="true"
		aria-labelledby="shortcuts-title"
		tabindex="-1"
		bind:this={shortcutsEl}
		onclick={onShortcutsOverlayClick}
		onkeydown={onShortcutsKeydown}
	>
		{#if shortcuts.modalOpen}
			<div class={MODAL_CONTENT}>
				<button
					class={SHORTCUTS_CLOSE}
					type="button"
					aria-label={ui('tooltip.close', 'Close')}
					bind:this={shortcutsCloseBtn}
					onclick={closeShortcuts}
				>
					<Icon name="x" size={16} />
				</button>
				<h2 id="shortcuts-title" class="m-0 mb-3 shrink-0 text-[1.3rem] leading-[24.95px] text-text">
					{ui('tooltip.shortcuts', 'Shortcuts')}
				</h2>
				<div class="modal-body min-h-0 flex-1 overflow-y-auto">
					<div class="shortcuts-sections text-left" id="shortcuts-sections">
						<table class="shortcuts-table w-full max-w-[700px] border-collapse text-lg">
							{#each SHORTCUT_SECTIONS as sec (sec.titleKey)}
								<tbody>
									<tr class="shortcuts-head-row">
										<td colspan="2" class="px-0 pt-4 pb-1 text-left">
											<h3 class={SHORTCUT_HEAD}>
												{ui(sec.titleKey, sec.titleFallback)}
											</h3>
										</td>
									</tr>
									{#each shortcuts.sectionRows(sec) as row, i}
										<tr>
											<td class="w-[1%] whitespace-nowrap py-1 pr-3 text-left align-middle">
												{@html row.html}
											</td>
											<td class="py-1 pr-3 text-left align-middle">{row.label}</td>
										</tr>
									{/each}
								</tbody>
							{/each}
						</table>
					</div>
				</div>
			</div>
		{/if}
	</div>
	<PrintDialog />
	<PrintEditModal />
	<div class="toast-container fixed bottom-5 right-5 z-[900] flex flex-col gap-2" id="toast-container">
		{#each toasts() as t (t.id)}
			<div
				class="{TOAST} {t.kind === 'error'
					? 'bg-danger'
					: t.kind === 'info'
						? 'bg-accent'
						: 'bg-success'}"
			>
				<Icon
					name={t.kind === 'error' ? 'circle-alert' : t.kind === 'info' ? 'info' : 'circle-check'}
					size={16}
				/>
				<span>{t.message}</span>
			</div>
		{/each}
	</div>
{:else}
	<div class="body-wrap" id="body-wrap"></div>
{/if}
