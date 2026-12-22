/* Asset B — Avengers: Doomsday Cast & Universe Matrix
 * Strictly in-memory filtering and state: zero localStorage, sessionStorage, cookies, or beacons.
 */
(function () {
  "use strict";

  var searchInput = document.getElementById("castSearchInput");
  var filterTeam = document.getElementById("filterTeam");
  var filterFranchise = document.getElementById("filterFranchise");
  var filterConfirmation = document.getElementById("filterConfirmation");
  var filterIdentity = document.getElementById("filterIdentity");
  var resetBtn = document.getElementById("resetFiltersBtn");
  var emptyResetBtn = document.getElementById("emptyResetBtn");
  var toggleUnresolvedBtn = document.getElementById("toggleUnresolvedBtn");
  var unresolvedDetails = document.getElementById("unresolvedDetails");
  var resultsCountText = document.getElementById("resultsCountText");
  var activeFilterNote = document.getElementById("activeFilterNote");
  var emptyState = document.getElementById("emptyState");
  var matrixTableWrap = document.getElementById("matrixTableWrap");

  var rows = Array.prototype.slice.call(document.querySelectorAll(".cast-row"));
  var totalCount = rows.length;
  var unresolvedCount = document.querySelectorAll(".unresolved-card").length;

  var state = {
    query: "",
    team: "all",
    franchise: "all",
    confirmation: "all",
    identity: "all"
  };

  function getSelectedLabel(selectEl) {
    if (!selectEl || selectEl.selectedIndex < 0) {
      return "";
    }
    return selectEl.options[selectEl.selectedIndex].text;
  }

  function applyFilters() {
    var tokens = state.query
      .trim()
      .toLowerCase()
      .split(/\s+/)
      .filter(function (t) {
        return t.length > 0;
      });

    var visibleCount = 0;

    rows.forEach(function (row) {
      var rowTeam = row.getAttribute("data-team") || "";
      var rowFranchise = row.getAttribute("data-franchise") || "";
      var rowConfirmation = row.getAttribute("data-confirmation") || "";
      var rowIdentity = row.getAttribute("data-identity") || "";
      var rowSearch = row.getAttribute("data-search") || "";

      var matches = true;
      if (state.team !== "all" && rowTeam !== state.team) {
        matches = false;
      }
      if (matches && state.franchise !== "all" && rowFranchise !== state.franchise) {
        matches = false;
      }
      if (matches && state.confirmation !== "all" && rowConfirmation !== state.confirmation) {
        matches = false;
      }
      if (matches && state.identity !== "all" && rowIdentity !== state.identity) {
        matches = false;
      }
      if (matches && tokens.length > 0) {
        for (var i = 0; i < tokens.length; i += 1) {
          if (rowSearch.indexOf(tokens[i]) === -1) {
            matches = false;
            break;
          }
        }
      }

      if (matches) {
        row.classList.remove("hidden");
        visibleCount += 1;
      } else {
        row.classList.add("hidden");
      }
    });

    if (resultsCountText) {
      resultsCountText.innerHTML =
        "Showing <strong>" +
        String(visibleCount) +
        "</strong> of <strong>" +
        String(totalCount) +
        "</strong> verified cast records";
    }

    var activeParts = [];
    if (state.query.trim()) {
      activeParts.push('Search: "' + state.query.trim() + '"');
    }
    if (state.team !== "all") {
      activeParts.push("Team: " + getSelectedLabel(filterTeam));
    }
    if (state.franchise !== "all") {
      activeParts.push("Continuity: " + getSelectedLabel(filterFranchise));
    }
    if (state.confirmation !== "all") {
      activeParts.push("Confirmation: " + getSelectedLabel(filterConfirmation));
    }
    if (state.identity !== "all") {
      activeParts.push("Identity: " + getSelectedLabel(filterIdentity));
    }

    if (activeFilterNote) {
      activeFilterNote.textContent =
        activeParts.length > 0
          ? "Active filters — " + activeParts.join(" · ")
          : "Rumours and secondary-only counts excluded from default matrix";
    }

    if (emptyState && matrixTableWrap) {
      if (visibleCount === 0) {
        emptyState.classList.remove("hidden");
        matrixTableWrap.classList.add("hidden");
      } else {
        emptyState.classList.add("hidden");
        matrixTableWrap.classList.remove("hidden");
      }
    }
  }

  function resetAllFilters() {
    state.query = "";
    state.team = "all";
    state.franchise = "all";
    state.confirmation = "all";
    state.identity = "all";

    if (searchInput) {
      searchInput.value = "";
    }
    if (filterTeam) {
      filterTeam.value = "all";
    }
    if (filterFranchise) {
      filterFranchise.value = "all";
    }
    if (filterConfirmation) {
      filterConfirmation.value = "all";
    }
    if (filterIdentity) {
      filterIdentity.value = "all";
    }
    applyFilters();
  }

  function syncUnresolvedButton() {
    if (!toggleUnresolvedBtn || !unresolvedDetails) {
      return;
    }
    var isOpen = Boolean(unresolvedDetails.open);
    toggleUnresolvedBtn.setAttribute("aria-expanded", isOpen ? "true" : "false");
    toggleUnresolvedBtn.textContent = isOpen
      ? "Hide unresolved items (" + String(unresolvedCount) + ")"
      : "Show unresolved items (" + String(unresolvedCount) + ")";
  }

  if (searchInput) {
    searchInput.addEventListener("input", function () {
      state.query = searchInput.value || "";
      applyFilters();
    });
  }

  if (filterTeam) {
    filterTeam.addEventListener("change", function () {
      state.team = filterTeam.value || "all";
      applyFilters();
    });
  }

  if (filterFranchise) {
    filterFranchise.addEventListener("change", function () {
      state.franchise = filterFranchise.value || "all";
      applyFilters();
    });
  }

  if (filterConfirmation) {
    filterConfirmation.addEventListener("change", function () {
      state.confirmation = filterConfirmation.value || "all";
      applyFilters();
    });
  }

  if (filterIdentity) {
    filterIdentity.addEventListener("change", function () {
      state.identity = filterIdentity.value || "all";
      applyFilters();
    });
  }

  if (resetBtn) {
    resetBtn.addEventListener("click", resetAllFilters);
  }

  if (emptyResetBtn) {
    emptyResetBtn.addEventListener("click", function () {
      resetAllFilters();
      if (searchInput) {
        searchInput.focus();
      }
    });
  }

  if (toggleUnresolvedBtn && unresolvedDetails) {
    toggleUnresolvedBtn.addEventListener("click", function () {
      unresolvedDetails.open = !unresolvedDetails.open;
      syncUnresolvedButton();
      if (unresolvedDetails.open) {
        unresolvedDetails.scrollIntoView({ behavior: "smooth", block: "nearest" });
      }
    });
    unresolvedDetails.addEventListener("toggle", syncUnresolvedButton);
  }

  syncUnresolvedButton();
  applyFilters();
})();
