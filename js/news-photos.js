(() => {
  const viewer = document.querySelector('.photo-viewer');
  if (!viewer) return;
  const image = viewer.querySelector('img');
  const caption = viewer.querySelector('figcaption');

  for (const link of document.querySelectorAll('.feature-photo')) {
    const photo = link.querySelector('img');
    const figure = link.closest('figure');
    // A fresh clone may lack local photos, or a later gallery may retire them.
    function handleMissingPhoto() {
      if (!link.dataset.fallback) {
        figure.remove();
        return;
      }
      link.href = link.dataset.fallback;
      delete link.dataset.fallback;
      photo.src = link.href;
      photo.alt = figure.querySelector('figcaption').textContent = 'IEEE CSCloud 2026 颁奖与学术报告现场';
      figure.classList.add('feature-panorama');
    }
    photo.addEventListener('error', handleMissingPhoto);
    if (photo.complete && !photo.naturalWidth) handleMissingPhoto();

    if (!viewer.showModal) continue;
    link.addEventListener('click', event => {
      if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      image.src = link.href;
      image.alt = photo.alt;
      caption.textContent = figure.querySelector('figcaption').textContent;
      viewer.showModal();
    });
  }

  viewer.addEventListener('click', event => {
    if (event.target === viewer) viewer.close();
  });
  viewer.addEventListener('close', () => image.removeAttribute('src'));
})();
