<script>
	import { ui } from '$lib/core.svelte.js';
	import { tree } from '$lib/filters.svelte.js';

	let { onselect } = $props();
	let barEl = $state(null);
	let openSubEl = null;
	let openItemEl = null;
	let openTimer = 0;
	let closeTimer = 0;
	const path = $derived.by(() => {
		void tree.version;
		const out = [];
		if (tree.radioId) {
			let n = tree.node(tree.radioId);
			while (n) {
				out.unshift(n);
				n = tree.parent(n.id);
			}
		}
		return out;
	});
	const kids = $derived.by(() => {
		void tree.version;
		if (tree.radioId) {
			const n = tree.node(tree.radioId);
			return n ? n.children || [] : [];
		}
		return tree.nodes || [];
	});
	const triggerLabel = $derived(ui('create.topic', 'Topic'));
	const clearHoverTimers = () => {
		clearTimeout(openTimer);
		clearTimeout(closeTimer);
	};
	function closeSubmenuNow() {
		if (openSubEl) openSubEl.style.display = '';
		openSubEl = openItemEl = null;
	}
	function openSubmenuNow(item, sub) {
		if (!item || !openSubEl || !openSubEl.contains(item)) closeSubmenuNow();
		const rect = item.getBoundingClientRect();
		Object.assign(sub.style, {
			top: rect.top + 'px',
			left: rect.right + 'px',
			display: 'block'
		});
		const sr = sub.getBoundingClientRect();
		if (sr.right > window.innerWidth) sub.style.left = rect.left - sr.width + 'px';
		if (sr.bottom > window.innerHeight) {
			sub.style.top = window.innerHeight - sr.height - 4 + 'px';
		}
		openSubEl = sub;
		openItemEl = item;
	}
	function closeAllMenus() {
		clearHoverTimers();
		openSubEl = openItemEl = null;
		if (!barEl) return;
		barEl.querySelectorAll('.topic-children-menu').forEach((m) => m.classList.remove('open'));
		barEl.querySelectorAll('.topic-submenu').forEach((m) => (m.style.display = ''));
	}
	function onBarOver(e) {
		const item = e.target.closest ? e.target.closest('.topic-menu-item') : null;
		const sub = item && item.querySelector(':scope > .topic-submenu');
		if (!sub) return;
		clearTimeout(closeTimer);
		clearTimeout(openTimer);
		openTimer = setTimeout(() => openSubmenuNow(item, sub), 150);
	}
	function onBarOut(e) {
		const item = e.target.closest ? e.target.closest('.topic-menu-item') : null;
		if (!item) return;
		const sub = item.querySelector(':scope > .topic-submenu');
		if (!sub) return;
		const to = e.relatedTarget;
		if (to && (item.contains(to) || (openSubEl && openSubEl.contains(to)))) return;
		clearHoverTimers();
		closeTimer = setTimeout(closeSubmenuNow, 250);
	}
	function onBarClick(e) {
		const item = e.target.closest ? e.target.closest('.topic-menu-item[data-id]') : null;
		if (item) {
			e.preventDefault();
			e.stopPropagation();
			closeAllMenus();
			onselect?.(item.dataset.id);
			return;
		}
		const crumb = e.target.closest ? e.target.closest('.topic-current[data-id]') : null;
		if (crumb && !crumb.classList.contains('has-menu')) {
			const crumbs = Array.from(barEl.querySelectorAll('.topic-current[data-id]'));
			const parent = crumbs[crumbs.indexOf(crumb) - 1];
			onselect?.(parent ? parent.dataset.id : '');
			return;
		}
		const trigger = e.target.closest ? e.target.closest('.topic-dropdown-trigger') : null;
		if (!trigger) return;
		e.preventDefault();
		e.stopPropagation();
		const menu = trigger.nextElementSibling;
		if (!menu) return;
		const wasOpen = menu.classList.contains('open');
		closeAllMenus();
		if (!wasOpen) menu.classList.add('open');
	}
	function onBarKeydown(e) {
		if (e.key === 'Enter' || e.key === ' ') onBarClick(e);
	}
	$effect(() => {
		const docClick = (e) => {
			if (barEl && e.target instanceof Element && !barEl.contains(e.target)) closeAllMenus();
		};
		const docKey = (e) => {
			if (e.key === 'Escape') closeAllMenus();
		};
		document.addEventListener('click', docClick);
		document.addEventListener('keydown', docKey);
		return () => {
			document.removeEventListener('click', docClick);
			document.removeEventListener('keydown', docKey);
			clearHoverTimers();
		};
	});
</script>

{#snippet menuNode(node)}
	{#if node.children && node.children.length}
		<div class="topic-menu-item" data-id={node.id}>
			<span>{node.name}</span><span class="caret"></span>
			<div class="topic-submenu">
				{#each node.children as c (c.id)}
					{@render menuNode(c)}
				{/each}
			</div>
		</div>
	{:else}
		<button type="button" class="topic-menu-item" data-id={node.id}>
			<span>{node.name}</span>
		</button>
	{/if}
{/snippet}

<div
	class="breadcrumb-bar mb-3 overflow-visible py-1.5 text-md text-text-secondary"
	id="topic-bar"
	bind:this={barEl}
	role="button"
	tabindex="-1"
	onmouseover={onBarOver}
	onmouseout={onBarOut}
	onfocusin={onBarOver}
	onfocusout={onBarOut}
	onclick={onBarClick}
	onkeydown={onBarKeydown}
>
	{#if path.length === 0 && kids.length === 0}
		<span>{triggerLabel}</span>
	{:else}
		{#each path as crumb, i (crumb.id)}
			{#if i > 0}&gt; {/if}<span class="topic-current" data-id={crumb.id}>{crumb.name}</span>
		{/each}
		{#if kids.length}
			{#if path.length}&gt; {/if}
			<span class="topic-current has-menu" data-text={triggerLabel}>
				<button class="topic-dropdown-trigger" type="button">{triggerLabel}</button>
				<div class="topic-children-menu">
					{#each kids as k (k.id)}
						{@render menuNode(k)}
					{/each}
				</div>
			</span>
		{/if}
	{/if}
</div>
