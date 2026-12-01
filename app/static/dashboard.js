if (typeof Chart !== "undefined") {
  document.querySelectorAll("canvas[data-chart]").forEach((canvas) => {
    const points = JSON.parse(canvas.dataset.points);
    const isTimeline = canvas.dataset.chart === "timeline";
    canvas.parentElement.hidden = false;
    new Chart(canvas, {
      type: isTimeline ? "bar" : "doughnut",
      data: {
        labels: points.map(([label]) => label),
        datasets: [{
          label: "Avis",
          data: points.map(([, count]) => count),
          backgroundColor: isTimeline ? "#188267" : ["#188267", "#a5d8bb", "#5cb996", "#416c5e"],
          borderRadius: isTimeline ? 4 : 0,
        }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: false,
        scales: isTimeline ? { y: { beginAtZero: true, ticks: { precision: 0 } } } : {},
        plugins: { legend: { display: !isTimeline, position: "bottom" } },
      },
    });
    canvas.closest(".chart-panel").querySelector(".chart-data").open = false;
  });
}
