const INSIGHTS_URL = "https://insights-dqcvh9dgaed8cme8.canadacentral-01.azurewebsites.net/api/insights";
const RECIPES_URL = "https://insights-dqcvh9dgaed8cme8.canadacentral-01.azurewebsites.net/api/recipes";
const REGISTER_URL = "https://insights-dqcvh9dgaed8cme8.canadacentral-01.azurewebsites.net/api/register";
const LOGIN_URL = "https://insights-dqcvh9dgaed8cme8.canadacentral-01.azurewebsites.net/api/login";
const ME_URL = "https://insights-dqcvh9dgaed8cme8.canadacentral-01.azurewebsites.net/api/me";

let allData = null;
let barChartInstance = null;
let pieChartInstance = null;
let scatterChartInstance = null;
let recipePage = 1;
const recipePageSize = 5;

function getToken() {
  return localStorage.getItem("authToken");
}

function setToken(token) {
  localStorage.setItem("authToken", token);
}

function clearToken() {
  localStorage.removeItem("authToken");
}

function showAuthSection() {
  document.getElementById("authSection").classList.remove("hidden");
  document.getElementById("dashboardSection").classList.add("hidden");
}

function showDashboardSection() {
  document.getElementById("authSection").classList.add("hidden");
  document.getElementById("dashboardSection").classList.remove("hidden");
}

function setAuthMessage(message, isError = true) {
  const el = document.getElementById("authMessage");
  el.textContent = message;
  el.className = isError
    ? "mt-4 text-sm text-red-600"
    : "mt-4 text-sm text-green-600";
}

async function fetchWithAuth(url, options = {}) {
  const token = getToken();

  const headers = {
    ...(options.headers || {}),
    "Authorization": `Bearer ${token}`
  };

  return fetch(url, {
    ...options,
    headers
  });
}

function captureTokenFromUrl() {
  const params = new URLSearchParams(window.location.search);
  const token = params.get("token");

  if (token) {
    setToken(token);
    window.history.replaceState({}, document.title, window.location.pathname);
  }
}

async function restoreSession() {
  const token = getToken();

  if (!token) {
    showAuthSection();
    return;
  }

  try {
    const response = await fetchWithAuth(ME_URL);

    if (!response.ok) {
      throw new Error("Session invalid");
    }

    const data = await response.json();
    document.getElementById("currentUserName").textContent = `Hello, ${data.user.name}`;
    showDashboardSection();

    await loadInsights();
  } catch (error) {
    clearToken();
    showAuthSection();
  }
}

async function registerUser() {
  try {
    const name = document.getElementById("authName").value.trim();
    const email = document.getElementById("authEmail").value.trim();
    const password = document.getElementById("authPassword").value.trim();

    const response = await fetch(REGISTER_URL, {
      method: "POST",
      headers: {
        "Content-Type": "application/json"
      },
      body: JSON.stringify({ name, email, password })
    });

    const data = await response.json();

    if (!response.ok) {
      throw new Error(data.error || "Registration failed");
    }

    setToken(data.token);
    document.getElementById("currentUserName").textContent = `Hello, ${data.user.name}`;
    setAuthMessage("Registration successful", false);
    showDashboardSection();
    await loadInsights();
  } catch (error) {
    console.error("Register error:", error);
    setAuthMessage(error.message || "Registration failed");
  }
}

async function loginUser() {
  try {
    const email = document.getElementById("authEmail").value.trim();
    const password = document.getElementById("authPassword").value.trim();

    const response = await fetch(LOGIN_URL, {
      method: "POST",
      headers: {
        "Content-Type": "application/json"
      },
      body: JSON.stringify({ email, password })
    });

    const data = await response.json();

    if (!response.ok) {
      throw new Error(data.error || "Login failed");
    }

    setToken(data.token);
    document.getElementById("currentUserName").textContent = `Hello, ${data.user.name}`;
    setAuthMessage("Login successful", false);
    showDashboardSection();
    await loadInsights();
  } catch (error) {
    console.error("Login error:", error);
    setAuthMessage(error.message || "Login failed");
  }
}

function logoutUser() {
  clearToken();
  allData = null;
  document.getElementById("currentUserName").textContent = "";
  showAuthSection();
}

async function loadInsights() {
  try {
    const response = await fetchWithAuth(INSIGHTS_URL);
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

async function loadRecipes() {
  try {
    const dietType = document.getElementById("recipeDietFilter").value;
    const q = document.getElementById("recipeSearchInput").value.trim();

    const url = `${RECIPES_URL}?dietType=${encodeURIComponent(dietType)}&q=${encodeURIComponent(q)}&page=${recipePage}&pageSize=${recipePageSize}`;

    const response = await fetchWithAuth(url);
    if (!response.ok) throw new Error("Failed to fetch recipes");

    const data = await response.json();
    renderRecipeResults(data);
  } catch (error) {
    console.error("Error loading recipes:", error);
    alert("Failed to load recipes.");
  }
}

function renderRecipeResults(data) {
  const container = document.getElementById("recipeResults");

  if (!data.items || !data.items.length) {
    container.innerHTML = "<p class='text-gray-500'>No recipes found.</p>";
    return;
  }

  let html = `
    <table class="min-w-full text-sm border border-gray-200">
      <thead>
        <tr class="bg-gray-200">
          <th class="border px-2 py-1">Diet Type</th>
          <th class="border px-2 py-1">Cuisine Type</th>
          <th class="border px-2 py-1">Protein</th>
          <th class="border px-2 py-1">Carbs</th>
          <th class="border px-2 py-1">Fat</th>
        </tr>
      </thead>
      <tbody>
  `;

  data.items.forEach(item => {
    html += `
      <tr>
        <td class="border px-2 py-1">${item.diet_type}</td>
        <td class="border px-2 py-1">${item.cuisine_type}</td>
        <td class="border px-2 py-1">${Number(item.protein).toFixed(2)}</td>
        <td class="border px-2 py-1">${Number(item.carbs).toFixed(2)}</td>
        <td class="border px-2 py-1">${Number(item.fat).toFixed(2)}</td>
      </tr>
    `;
  });

  html += `</tbody></table>`;
  html += `<p class="mt-2 text-sm text-gray-600">Page ${data.page} • Showing ${data.items.length} of ${data.total} results</p>`;

  container.innerHTML = html;
}

document.addEventListener("DOMContentLoaded", () => {
  captureTokenFromUrl();

  document.getElementById("loginBtn").addEventListener("click", loginUser);
  document.getElementById("registerBtn").addEventListener("click", registerUser);
  document.getElementById("logoutBtn").addEventListener("click", logoutUser);

  const githubBtn = document.getElementById("githubLoginBtn");
  if (githubBtn) {
    githubBtn.addEventListener("click", () => {
      window.location.href = "https://insights-dqcvh9dgaed8cme8.canadacentral-01.azurewebsites.net/api/oauth/github/start";
    });
  }

  document.getElementById("dietFilter").addEventListener("change", renderAllCharts);
  document.getElementById("refreshBtn").addEventListener("click", loadInsights);

  document.getElementById("recipeSearchBtn").addEventListener("click", () => {
    recipePage = 1;
    loadRecipes();
  });

  document.getElementById("prevPageBtn").addEventListener("click", () => {
    if (recipePage > 1) {
      recipePage--;
      loadRecipes();
    }
  });

  document.getElementById("nextPageBtn").addEventListener("click", () => {
    recipePage++;
    loadRecipes();
  });

  restoreSession();
});