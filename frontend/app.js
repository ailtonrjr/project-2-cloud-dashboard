const API_URL = "https://diet-analysis-afb4ceacghajcsbp.canadacentral-01.azurewebsites.net/api/insights";

    let allData = null;
    let barChartInstance = null;
    let pieChartInstance = null;
    let scatterChartInstance = null;

    async function loadInsights() {
      try {
        const response = await fetch(API_URL);
        if (!response.ok) throw new Error("Failed to fetch insights");
        const data = await response.json();

        allData = data;

        updateMetadata(data);
        populateFilter(data.avgMacros);
        renderAllCharts();
      } catch (error) {
        console.error("Error loading insights:", error);
        alert("Failed to load insights from Azure Function.");
      }
    }

    function updateMetadata(data) {
      document.getElementById("executionTime").textContent = `${data.executionTimeMs} ms`;
      document.getElementById("lastUpdated").textContent = data.lastUpdatedUtc || "--";
      document.getElementById("recordsAnalyzed").textContent = data.recordsAnalyzed || "--";
    }

    function populateFilter(avgMacros) {
      const filter = document.getElementById("dietFilter");
      const currentValue = filter.value;

      filter.innerHTML = `<option value="all">All Diet Types</option>`;

      avgMacros.forEach(item => {
        const opt = document.createElement("option");
        opt.value = item.Diet_type || item.diet_type;
        opt.textContent = item.Diet_type || item.diet_type;
        filter.appendChild(opt);
      });

      filter.value = currentValue || "all";
    }

    function getFilteredAvgMacros() {
      const selectedDiet = document.getElementById("dietFilter").value;
      const rows = allData.avgMacros || [];

      if (selectedDiet === "all") return rows;

      return rows.filter(r => (r.Diet_type || r.diet_type) === selectedDiet);
    }

    function getFilteredScatterData() {
      const selectedDiet = document.getElementById("dietFilter").value;
      const rows = allData.scatterData || [];

      if (selectedDiet === "all") return rows;

      return rows.filter(r => r.diet_type === selectedDiet);
    }

    function getFilteredDistribution() {
      const selectedDiet = document.getElementById("dietFilter").value;
      const rows = allData.dietDistribution || [];

      if (selectedDiet === "all") return rows;

      return rows.filter(r => r.diet_type === selectedDiet);
    }

    function getFilteredHeatmap() {
      const selectedDiet = document.getElementById("dietFilter").value;
      const rows = allData.heatmapData || [];

      if (selectedDiet === "all") return rows;

      return rows.filter(r => r.diet_type === selectedDiet);
    }

    function renderAllCharts() {
      renderBarChart(getFilteredAvgMacros());
      renderPieChart(getFilteredDistribution());
      renderScatterChart(getFilteredScatterData());
      renderHeatmap(getFilteredHeatmap());
    }

    function renderBarChart(rows) {
      const ctx = document.getElementById("barChart").getContext("2d");

      const labels = rows.map(r => r.Diet_type || r.diet_type);
      const protein = rows.map(r => r.protein);
      const carbs = rows.map(r => r.carbs);
      const fat = rows.map(r => r.fat);

      if (barChartInstance) barChartInstance.destroy();

      barChartInstance = new Chart(ctx, {
        type: "bar",
        data: {
          labels,
          datasets: [
            { label: "Protein", data: protein },
            { label: "Carbs", data: carbs },
            { label: "Fat", data: fat }
          ]
        },
        options: {
          responsive: true,
          plugins: {
            legend: { position: "top" }
          }
        }
      });
    }

    function renderPieChart(rows) {
      const ctx = document.getElementById("pieChart").getContext("2d");

      const labels = rows.map(r => r.diet_type);
      const counts = rows.map(r => r.count);

      if (pieChartInstance) pieChartInstance.destroy();

      pieChartInstance = new Chart(ctx, {
        type: "pie",
        data: {
          labels,
          datasets: [
            {
              label: "Diet Distribution",
              data: counts
            }
          ]
        },
        options: {
          responsive: true
        }
      });
    }

    function renderScatterChart(rows) {
      const ctx = document.getElementById("scatterPlot").getContext("2d");

      const points = rows.slice(0, 100).map(r => ({
        x: r.carbs,
        y: r.protein
      }));

      if (scatterChartInstance) scatterChartInstance.destroy();

      scatterChartInstance = new Chart(ctx, {
        type: "scatter",
        data: {
          datasets: [
            {
              label: "Protein vs Carbs",
              data: points
            }
          ]
        },
        options: {
          responsive: true,
          scales: {
            x: {
              title: {
                display: true,
                text: "Carbs"
              }
            },
            y: {
              title: {
                display: true,
                text: "Protein"
              }
            }
          }
        }
      });
    }

    function renderHeatmap(rows) {
      const heatmapDiv = document.getElementById("heatmap");

      if (!rows.length) {
        heatmapDiv.innerHTML = "<p class='text-gray-500'>No heatmap data available.</p>";
        return;
      }

      let html = `
        <table class="min-w-full text-sm border border-gray-200">
          <thead>
            <tr class="bg-gray-200">
              <th class="border px-2 py-1">Diet Type</th>
              <th class="border px-2 py-1">Metric</th>
              <th class="border px-2 py-1">Value</th>
            </tr>
          </thead>
          <tbody>
      `;

      rows.forEach(r => {
        html += `
          <tr>
            <td class="border px-2 py-1">${r.diet_type}</td>
            <td class="border px-2 py-1">${r.metric}</td>
            <td class="border px-2 py-1">${Number(r.value).toFixed(2)}</td>
          </tr>
        `;
      });

      html += `</tbody></table>`;
      heatmapDiv.innerHTML = html;
    }

    document.getElementById("dietFilter").addEventListener("change", renderAllCharts);
    document.getElementById("refreshBtn").addEventListener("click", loadInsights);

    loadInsights();