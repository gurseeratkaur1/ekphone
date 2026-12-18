# EkPhone web (T3)

React 19 + TypeScript + Vite + Tailwind v4. Parent, teacher and coordinator screens for EkPhone.

```powershell
npm install
npm run dev              # mock backend in the browser → http://localhost:5180
npm run dev:api          # real backend, needs .env.local (see .env.example)
npm run build            # typecheck + build to dist/
npm run check:fixtures   # mock solver reproduces LLD §10 scores
```

- Wireframes, routes and design language: [`../docs/WIREFRAMES.md`](../docs/WIREFRAMES.md)
- Backend contract and integration steps: [`../docs/INTEGRATION.md`](../docs/INTEGRATION.md)
- Design review and what changed: [`../docs/DESIGN_REVIEW.md`](../docs/DESIGN_REVIEW.md)

All data is synthetic.
