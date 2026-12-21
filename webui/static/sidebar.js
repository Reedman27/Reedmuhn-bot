(() => {
  // Some browsers preserve/restore the previous page's scroll position on
  // ordinary navigations (not just back/forward) once history.scrollRestoration
  // is left on 'auto' - most noticeable after a form POST redirects back to a
  // page you'd scrolled down on. history.scrollRestoration is already set to
  // 'manual' inline in <head> (before first paint); this is the belt-and-
  // suspenders reset for browsers that still don't land at the top.
  window.scrollTo(0, 0);
})();

(() => {
  const key='reedmuhn.sidebar.groups';
  let state={}; try { state=JSON.parse(localStorage.getItem(key)||'{}'); } catch(e) {}
  document.querySelectorAll('.nav-group').forEach(group => {
    const id=group.dataset.group, button=group.querySelector('.nav-group-title');
    const items=group.querySelector('.nav-group-items');
    const active=!!group.querySelector('a.active');
    const open=active || state[id] !== false;
    group.classList.toggle('collapsed',!open); button.setAttribute('aria-expanded',String(open));
    button.addEventListener('click',()=>{ const next=group.classList.toggle('collapsed')===false; button.setAttribute('aria-expanded',String(next)); state[id]=next; localStorage.setItem(key,JSON.stringify(state)); });
  });
})();

// Ctrl+K jumps straight to the Search page (which searches both pages and
// content - see search.html). No visible button for this; it's a quiet
// shortcut for people who want it, not a second search UI to maintain.
(() => {
  const searchLink = document.querySelector('#sidebar-nav a[href$="/search"]');
  if (!searchLink) return;
  document.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
      e.preventDefault();
      location.href = searchLink.href;
    }
  });
})();


// Phones: the Menu button in the top bar shows and hides the page menu
// (style.css keeps it folded away under 760px wide).
(() => {
  const button = document.getElementById('sidebar-toggle');
  if (!button) return;
  const setOpen = (open) => {
    document.body.classList.toggle('sidebar-open', open);
    button.setAttribute('aria-expanded', String(open));
  };
  button.addEventListener('click', () => {
    const open = !document.body.classList.contains('sidebar-open');
    setOpen(open);
    // Show the current page, not always the top of the list.
    // Scroll only the menu's own list, never the page behind it.
    const nav = document.getElementById('sidebar-nav');
    const active = open && nav && nav.querySelector('a.active');
    if (active) {
      const offset = active.getBoundingClientRect().top - nav.getBoundingClientRect().top;
      nav.scrollTop += offset - nav.clientHeight / 2;
    }
  });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && document.body.classList.contains('sidebar-open')) { setOpen(false); button.focus(); }
  });
})();
