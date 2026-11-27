document.querySelector('#guardar-pdf').addEventListener('click', async () => {
  await document.fonts.ready;
  window.print();
});

