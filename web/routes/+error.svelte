<script>
	import { page } from '$app/state';
	import { ui } from '$lib/core.svelte.js';

	const message = $derived(
		page.error && page.error.message
			? page.error.message
			: ui('error.generic', 'Something went wrong.')
	);
	const hint = $derived(
		page.status === 404
			? ui('error.not_found', 'That page does not exist.')
			: ui('error.retry', 'The API may be unreachable — try reloading.')
	);
</script>

<svelte:head><title>{page.status} · Scifind</title></svelte:head>

<div class="mx-auto max-w-[40rem] px-4 py-16 text-center">
	<h2 class="mb-3 text-[2.4rem]">{page.status}</h2>
	<p>{message}</p>
	<p class="opacity-70">{hint}</p>
	<p><a href="/formulas" class="btn-primary">{ui('error.back', 'Back to formulas')}</a></p>
</div>
