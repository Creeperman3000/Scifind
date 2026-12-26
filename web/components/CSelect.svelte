<script module>
	const openMenus = new Set();
</script>

<script>
	import { onDestroy } from 'svelte';
	import Icon from './Icon.svelte';

	let {
		options = [],
		value,
		onchange,
		compact = false,
		fullWidth = false,
		ariaLabel = '',
		id = '',
		name = ''
	} = $props();

	const TRIGGER = 'sort-trigger cselect-trigger';
	const OPTION = [
		'sort-option flex items-center justify-between gap-2 w-full text-left',
		'text-sm font-[inherit] px-2 py-1 border-0 bg-transparent text-text',
		'cursor-pointer rounded-sm transition-colors duration-[120ms] hover:bg-bg-secondary'
	].join(' ');
	const MENU = [
		'dropdown-menu sort-menu cselect-menu absolute left-0 right-auto top-full',
		'min-w-full z-[90] origin-top-left p-0 max-h-60 overflow-y-auto bg-bg',
		'border border-border rounded-lg shadow-lg scrollbar-slim'
	].join(' ');
	const MENU_OPEN = ' open block animate-menu-in rounded-t-none border-t-0 rounded-b-sm';
	const MENU_CLOSING = ' closing block pointer-events-none animate-menu-out';

	let open = $state(false);
	let closing = $state(false);
	// svelte-ignore state_referenced_locally
	let chosen = $state(value);
	let sizeWidth = $state(0);
	let labelKey = $state(0);
	let animateLabel = $state(false);
	let wrap;

	$effect(() => {
		chosen = value;
	});

	const selected = $derived(options.find((o) => o.value === chosen));
	const rest = $derived(options.filter((o) => o.value !== chosen));

	function openMenu() {
		for (const closeOther of [...openMenus]) closeOther();
		closing = false;
		open = true;
		openMenus.add(close);
	}
	function close() {
		if (!open) return;
		openMenus.delete(close);
		open = false;
		closing = true;
	}
	onDestroy(() => openMenus.delete(close));

	function commit(opt) {
		close();
		if (opt.value === chosen) return;
		chosen = opt.value;
		animateLabel = true;
		labelKey++;
		onchange?.(opt.value);
	}

	function onDocClick(e) {
		if (open && wrap && !wrap.contains(e.target)) close();
	}
	function onTriggerClick(e) {
		e.stopPropagation();
		e.preventDefault();
		open ? close() : openMenu();
	}
</script>

<svelte:document onclick={onDocClick} />

<div class="cselect relative" bind:this={wrap}>
	{#if !compact && !fullWidth}
		<div class="cselect-sizer" aria-hidden="true" bind:clientWidth={sizeWidth}>
			{#each options as opt (opt.value)}
				<span class="cselect-sizer-row">
					<span>{opt.label}</span>
					<span class="inline-flex shrink-0">
						<Icon name="chevron-down" size={14} />
					</span>
				</span>
			{/each}
		</div>
	{/if}
	<button
		type="button"
		{id}
		class="{TRIGGER}{compact ? ' compact' : ''}{open
			? ' open rounded-b-none border-b-transparent'
			: ''}"
		aria-haspopup="listbox"
		aria-expanded={open}
		aria-label={ariaLabel}
		style={!compact && !fullWidth && sizeWidth
			? 'min-width:' + sizeWidth + 'px'
			: ''}
		onclick={onTriggerClick}
	>
		{#key labelKey}
			<span class="cselect-label" class:label-in={animateLabel}>
				{selected ? selected.label : ''}
			</span>
		{/key}
		{#if !compact}
			<span class="inline-flex shrink-0">
				<Icon name="chevron-down" size={14} />
			</span>
		{/if}
	</button>
	{#if open || closing}
		<div
			class="{MENU}{compact ? ' compact' : ''}{open ? MENU_OPEN : ''}{closing
				? MENU_CLOSING
				: ''}"
			role="listbox"
			onanimationend={() => (closing = false)}
		>
			{#each rest as opt (opt.value)}
				<button
					type="button"
					class="{OPTION}{compact ? ' justify-center' : ''}"
					role="option"
					aria-selected="false"
					onclick={(e) => {
						e.stopPropagation();
						commit(opt);
					}}
				>
					<span>{opt.label}</span>
				</button>
			{/each}
		</div>
	{/if}
	{#if name}
		<input type="hidden" name={name} value={chosen} />
	{/if}
</div>
