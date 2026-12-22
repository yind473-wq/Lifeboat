import "./layout.css";
document.querySelector("button").addEventListener("click", async () => {
  const { books } = await import("./catalog.js");
  const rows = books.map(book => {
    const item = document.createElement("li");
    item.textContent = book;
    return item;
  });
  document.querySelector("ol").replaceChildren(...rows);
});
