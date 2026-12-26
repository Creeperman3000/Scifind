<script>
	import { overlays } from '$lib/core.svelte.js';
	import { copyFormula } from '$lib/ui.js';
	import Icon from './Icon.svelte';

	// #formula-copy-menu is expected by shortcuts and CSS.
	let { showSql = false } = $props();
	let open = $state(false);

	const COPY_BTN = [
		'formula-copy-btn inline-flex h-7 w-7 cursor-pointer items-center justify-center',
		'rounded-sm border-0 bg-bg-tertiary text-text-secondary',
		'transition-colors duration-[120ms] hover:bg-border hover:text-text'
	].join(' ');
	const MENU = [
		'dropdown-menu formula-copy-menu absolute top-[calc(100%+4px)] right-0 z-50',
		'min-w-[140px] rounded-lg border border-border bg-bg p-1 shadow-lg'
	].join(' ');
	const COPY_ITEM = [
		'flex w-full cursor-pointer items-center rounded-xs border-0 bg-transparent',
		'px-3 py-1.5 text-left text-md text-text hover:bg-bg-secondary'
	].join(' ');
	const ITEMS = [
		['copy-formula-latex', 'latex', 'LaTeX'],
		['copy-formula-unicode', 'unicode', 'Unicode'],
		['copy-formula-image-png', 'png', 'PNG'],
		['copy-formula-image-svg', 'svg', 'SVG']
	];

	function onDocClick(e) {
		if (open && e.target instanceof Element && !e.target.closest('.formula-copy-wrap')) {
			open = false;
		}
	}

	$effect(() => {
		document.addEventListener('click', onDocClick);
		return () => document.removeEventListener('click', onDocClick);
	});

	function toggle(e) {
		e.stopPropagation();
		open = !open;
	}
	function act(fmt) {
		open = false;
		copyFormula(fmt);
	}
	function openSql() {
		open = false;
		overlays.formulaSql = true;
	}
</script>

<div class="formula-copy-wrap absolute top-2 right-2 z-[2]">
	<button
		class={COPY_BTN}
		data-action="toggle-copy-menu"
		type="button"
		onclick={toggle}
	>
		<Icon name="copy" size={16} />
	</button>
	<div class={MENU} class:open id="formula-copy-menu">
		{#each ITEMS as [action, fmt, label] (action)}
			<button
				class={COPY_ITEM}
				data-action={action}
				type="button"
				onclick={() => act(fmt)}
			>
				{label}
			</button>
		{/each}
		{#if showSql}
			<button
				class={COPY_ITEM}
				data-action="open-formula-sql"
				type="button"
				onclick={openSql}
			>
				SQL
			</button>
		{/if}
	</div>
</div>
