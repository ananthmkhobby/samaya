import {defineConfig} from 'vite';
const target = process.env.VITE_API_TARGET || 'http://api:8000';
export default defineConfig({server: {proxy: {'/api': target, '/admin': target, '/static': target, '/health': target}}});
