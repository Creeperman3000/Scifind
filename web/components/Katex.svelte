<script>
	import { onKatexReady, KATEX_TRUST, katexMacros } from '$lib/ui.js';

	// `fit` enables \htmlClass (const-value) with strict off.
	let { tex = '', display = false, fit = false } = $props();

	let host;
	let rendered = false;
	let mounted = false;

	function render() {
		if (!mounted || !host || typeof window.katex === 'undefined') return;
		if (!tex) {
			host.textContent = '';
			return;
		}
		try {
			window.katex.render(tex, host, {
				displayMode: display,
				throwOnError: false,
				macros: katexMacros(),
				strict: fit ? false : undefined,
				trust: KATEX_TRUST
			});
			rendered = true;
		} catch {
			/* leave for retry */
		}
	}

	$effect(() => {
		tex;
		display;
		fit;
		mounted = true;
		rendered = false;
		render();
		if (!rendered) onKatexReady(render);
		return () => (mounted = false);
	});
</script>

<span bind:this={host}></span>
