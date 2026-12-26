<script>
	import { tree, filterState } from '$lib/filters.svelte.js';
	import { shortcuts } from '$lib/shortcuts.svelte.js';
	import { ui } from '$lib/core.svelte.js';
	import { replayClass } from '$lib/ui.js';
	import Icon from './Icon.svelte';

	let { mode = 'checkbox' } = $props();

	const FILTER_BTN = [
		'filter-btn inline-flex cursor-pointer items-center justify-center rounded-sm',
		'border-0 bg-transparent p-0.5 leading-none text-text hover:bg-bg-secondary',
		'focus-ring'
	].join(' ');

	const deselectDisabled = $derived.by(() => {
		void tree.version;
		return mode === 'checkbox' && tree.topCheckedIds().length === 0;
	});
	const selectDisabled = $derived.by(() => {
		void tree.version;
		if (mode === 'radio') return !tree.radioId;
		return tree.allRootNodesChecked();
	});

	function selectAll() {
		if (mode === 'radio') {
			tree.setRadio(null);
			return;
		}
		tree.bulkCheck(true);
		filterState.apply();
	}
	function deselectAll() {
		if (mode !== 'checkbox') return;
		tree.bulkCheck(false);
		filterState.apply();
	}

	// The checked set is a plain Set; reading tree.version makes rows reactive.
	function rowInfo(node, depth) {
		void tree.version;
		const hasChildren = !!(node.children && node.children.length);
		const open = tree.isOpen(node.id);
		const checked = tree.isChecked(node.id);
		const indeterminate = tree.isIndeterminate(node.id);
		let underIndeterminate = false;
		for (let p = tree.parent(node.id); p; p = tree.parent(p.id)) {
			if (tree.isIndeterminate(p.id)) {
				underIndeterminate = true;
				break;
			}
		}
		const selected = mode === 'radio' && tree.radioId === node.id;
		const cls =
			'tree-row ' +
			(hasChildren ? (open ? 'open' : 'closed') : 'leaf') +
			(indeterminate ? ' indeterminate' : checked ? ' checked' : '') +
			(selected ? ' selected' : '') +
			(depth === 0 || indeterminate || underIndeterminate ? ' always-visible' : '');
		return { hasChildren, open, checked, indeterminate, selected, cls };
	}
	function toggleOpen(e, id) {
		e.stopPropagation();
		tree.toggleOpen(id);
	}
	function toggleCheck(e, id) {
		e.stopPropagation();
		tree.toggleNode(id);
		filterState.apply();
	}
	function onRowClick(node) {
		if (mode === 'radio') tree.setRadio(tree.radioId === node.id ? null : node.id);
	}
	function onRowKeydown(e, node) {
		if (e.key === 'Enter' || e.key === ' ') onRowClick(node);
	}
	function onToggleKeydown(e, id) {
		if (e.key === 'Enter' || e.key === ' ') toggleOpen(e, id);
	}
	function onCheckKeydown(e, id) {
		if (e.key === 'Enter' || e.key === ' ') toggleCheck(e, id);
	}
</script>

{#snippet treeRow(node, depth)}
	{@const st = rowInfo(node, depth)}
	<div
		class={st.cls}
		data-id={node.id}
		data-depth={depth}
		style="padding-left:{depth * 24}px"
		role="button"
		tabindex={mode === 'radio' ? 0 : -1}
		onclick={() => onRowClick(node)}
		onkeydown={(e) => onRowKeydown(e, node)}
		ondblclick={(e) => e.stopPropagation()}
	>
		{#if st.hasChildren}
			<span
				class="tree-toggler"
				onclick={(e) => toggleOpen(e, node.id)}
				onkeydown={(e) => onToggleKeydown(e, node.id)}
				role="button"
				tabindex="0"
				aria-label={st.open ? 'Collapse' : 'Expand'}
				aria-expanded={st.open}
			></span>
		{:else}
			<span class="tree-leaf-spacer" aria-hidden="true"></span>
		{/if}
		<span class="tree-label">
			{#if mode === 'radio'}
				<span class="tree-radio" aria-hidden="true"></span>
			{:else}
				<span
					class="tree-checkbox"
					onclick={(e) => toggleCheck(e, node.id)}
					onkeydown={(e) => onCheckKeydown(e, node.id)}
					role="checkbox"
					tabindex="0"
					aria-label={node.name}
					aria-checked={st.indeterminate ? 'mixed' : st.checked ? 'true' : 'false'}
				></span>
			{/if}
			{node.name}
		</span>
	</div>
	{#if st.hasChildren && st.open}
		{#each node.children as child (child.id)}
			{@render treeRow(child, depth + 1)}
		{/each}
	{/if}
{/snippet}

<div class="section-label-row my-3 mb-1.5 flex flex-wrap items-center justify-between gap-1">
	<div class="section-label m-0 text-xs tracking-[0.05em] text-text-secondary">
		{ui('nav.tree', 'Tree')}
	</div>
	<div class="filter-buttons flex flex-wrap justify-end">
		{#if mode === 'checkbox'}
			<button
				class="{FILTER_BTN}{deselectDisabled ? ' pointer-events-none opacity-35' : ''}"
				id="tree-deselect-all"
				type="button"
				title={ui('filter.deselect_all', 'Deselect all topics')}
				onclick={deselectAll}
				onpointerdown={(e) => replayClass(e.currentTarget, 'icon-play')}
			>
				<Icon name="eraser" size={16} />
			</button>
		{/if}
		<button
			class="{FILTER_BTN}{selectDisabled ? ' pointer-events-none opacity-35' : ''}"
			id="tree-select-all"
			type="button"
			title={ui('filter.reset_tree', 'Reset tree')}
			onclick={selectAll}
			onpointerdown={(e) => replayClass(e.currentTarget, 'icon-play')}
		>
			<Icon name="rotate-ccw" size={16} />
		</button>
	</div>
</div>
<div id="science-tree" class:tree-nav={shortcuts.treeActive}>
	{#each tree.nodes as node (node.id)}
		{@render treeRow(node, 0)}
	{/each}
</div>
