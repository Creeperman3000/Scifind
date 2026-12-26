import adapter from '@sveltejs/adapter-static';

/** @type {import('@sveltejs/kit').Config} */
const config = {
	kit: {
		adapter: adapter({ fallback: 'index.html' }),
		alias: {
			$pages: 'pages',
			$components: 'components',
			$styles: 'styles'
		},
		files: {
			appTemplate: 'app.html',
			lib: 'lib',
			routes: 'routes'
		}
	}
};

export default config;
