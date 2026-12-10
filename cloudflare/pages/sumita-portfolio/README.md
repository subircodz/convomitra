# Sumita Sarkar portfolio

Static portfolio plus a private image manager, built for Cloudflare Pages Functions and R2.

## Features
- Public portfolio at /
- Private image manager at /admin/
- Password-based admin session with an HttpOnly, Secure, SameSite cookie
- Upload JPG, PNG and WebP (8 MB per file)
- Categories, captions, featured portrait, reorder and delete
- Images served through a same-origin Pages Function route

## Cloudflare setup
1. Create a Cloudflare Pages project named sumita-sarkar-portfolio from this repository.
2. Set production branch to main, root directory to cloudflare/pages/sumita-portfolio, build command blank, output directory .
3. Create an R2 Standard bucket named sumita-portfolio-images.
4. In Pages > Settings > Bindings, add an R2 bucket binding named exactly PORTFOLIO_IMAGES and select sumita-portfolio-images.
5. In Pages > Settings > Variables and Secrets, add encrypted secrets:
   - ADMIN_PASSWORD: choose a unique password of at least 16 characters.
   - SESSION_SECRET: generate a random secret of at least 32 characters.
6. Redeploy the Pages project after adding the binding and secrets.

## Free-tier note
Cloudflare R2 Standard currently includes 10 GB-month storage, 1 million Class A operations and 10 million Class B operations per month. Usage beyond the free allowance can be billed. Review Cloudflare's current pricing before enabling paid billing.

## Admin use
Open /admin/, sign in with the password stored as ADMIN_PASSWORD, and upload approved photos. Set one image to Featured to use it as the homepage portrait. Use the up/down controls to change gallery order.

## Security and privacy
- Never commit secrets to Git.
- Only upload photos with permission to publish them.
- Admin sessions expire after 8 hours.
- Only JPG, PNG and WebP uploads are accepted; SVG uploads are blocked.
