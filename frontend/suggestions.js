/* The script of suggestions.html. */
(function() {
  const API = window.FINACE_API_BASE || 'http://127.0.0.1:8000';
  const esc = value => window.finaceUI ? window.finaceUI.escapeHtml(value) : String(value ?? '');
  let currentUser = null;
  let allSuggestions = [];
  let suggestionToDelete = null;
  let currentPopupSuggestion = '';
  let popupEnabled = true;
  let MAX_SUGGESTIONS = 5;

  function canAddSuggestion() {
    return allSuggestions.length < MAX_SUGGESTIONS;
  }

  function showLimitModal() {
    document.getElementById('limit-modal').classList.add('open');
  }

  window.closeLimitModal = function() {
    document.getElementById('limit-modal').classList.remove('open');
  };

  function loadPopupPreference() {
    try {
      const saved = localStorage.getItem('finace_popup_enabled');
      if (saved !== null) {
        popupEnabled = saved === 'true';
      }
      updatePopupToggleUI();
    } catch (e) {
      console.warn('Could not load popup preference:', e);
    }
  }

  function updatePopupToggleUI() {
    const toggleSwitch = document.getElementById('popup-toggle-switch');
    if (toggleSwitch) {
      if (popupEnabled) {
        toggleSwitch.classList.add('active');
      } else {
        toggleSwitch.classList.remove('active');
      }
    }
  }

  window.togglePopupEnabled = function() {
    popupEnabled = !popupEnabled;
    updatePopupToggleUI();
    try {
      localStorage.setItem('finace_popup_enabled', popupEnabled);
      showToast(popupEnabled ? '🔔' : '🔕', popupEnabled ? 'Auto popup enabled' : 'Auto popup disabled');
    } catch (e) {
      console.warn('Could not save popup preference:', e);
    }
  };

  function loadUser() {
    try {
      const stored = localStorage.getItem('ft_user');
      if (stored) {
        currentUser = JSON.parse(stored);
        updateUserDisplay(true);
        loadSuggestions();
        loadPopupPreference();
      } else {
        updateUserDisplay(false);
        injectGuestBanner();
        renderSampleSuggestions();
      }
    } catch (error) {
      console.error('Failed to load user:', error);
      updateUserDisplay(false);
      renderSampleSuggestions();
    }
  }

  function updateUserDisplay(isLoggedIn) {
    const logoutBtn = document.getElementById('sidebar-logout-btn');

    if (isLoggedIn && currentUser) {
      const fullName = currentUser.fullName || currentUser.full_name || currentUser.name || 'User';
      const initials = fullName.split(' ').map(n => n[0]).join('').toUpperCase().slice(0, 2);

      document.getElementById('sidebar-av').textContent = initials;
      document.getElementById('sidebar-name').textContent = fullName;
      document.getElementById('sidebar-email').textContent = currentUser.email || '—';
      if (logoutBtn) logoutBtn.style.display = 'flex';
    } else {
      document.getElementById('sidebar-av').textContent = '?';
      document.getElementById('sidebar-name').textContent = 'Guest';
      document.getElementById('sidebar-email').textContent = 'Not logged in';
      if (logoutBtn) logoutBtn.style.display = 'none';
    }
  }

  function updateLimitNotice() {
    const count = allSuggestions.length;
    const noticeEl = document.getElementById('limit-notice');
    const countDisplayEl = document.getElementById('suggestion-count-display');

    if (countDisplayEl) {
      countDisplayEl.textContent = `${count}/${MAX_SUGGESTIONS} used`;
    }

    if (noticeEl) {
      if (count >= MAX_SUGGESTIONS) {
        noticeEl.classList.add('warning');
        noticeEl.querySelector('.limit-icon').textContent = '⚠️';
        noticeEl.querySelector('.limit-text').innerHTML = `<strong>Limit reached!</strong> You've saved ${count}/${MAX_SUGGESTIONS} suggestions. Delete some to add more.`;
      } else {
        noticeEl.classList.remove('warning');
        noticeEl.querySelector('.limit-icon').textContent = '📌';
        noticeEl.querySelector('.limit-text').innerHTML = `You can save up to <strong>${MAX_SUGGESTIONS} suggestions</strong>. <span id="suggestion-count-display">${count}/${MAX_SUGGESTIONS} used</span>`;
      }
    }
  }

  async function loadSuggestions() {
    if (!currentUser) return;

    try {
      const response = await fetch(`${API}/suggestions/${currentUser.id}`);
      if (!response.ok) throw new Error(`Request failed (${response.status})`);
      const data = await response.json();
      if (Number.isInteger(data.limit) && data.limit > 0) MAX_SUGGESTIONS = data.limit;

      // Show everything (older versions hid items past the limit, so they
      // could never be deleted).
      allSuggestions = data.suggestions || [];
      updateLimitNotice();
      renderSuggestions(allSuggestions);

      if (allSuggestions.length === 0) {
        document.getElementById('empty-state').style.display = 'block';
        document.getElementById('suggestions-container').innerHTML = '';
      } else {
        document.getElementById('empty-state').style.display = 'none';
      }
    } catch (error) {
      console.error('Failed to load suggestions:', error);
      showToast('❌', 'Failed to load suggestions');
    }
  }

  const SAMPLE_SUGGESTIONS = [
    { id: 1001, text: "Based on your income profile, you should maintain an emergency fund of at least 3-6 months of expenses (around ₹1.5-3 Lakhs). Consider parking this in a liquid mutual fund or high-interest savings account for easy access.", type: "ai_recommendation", source: "AI Analysis", created_at: new Date(Date.now() - 86400000).toISOString(), is_starred: true },
    { id: 1002, text: "Your salary-to-savings ratio suggests you can invest ₹10,000-15,000 per month via SIP. Start with a diversified equity mutual fund for long-term wealth creation. Index funds like Nifty 50 ETFs are a great low-cost option.", type: "ai_recommendation", source: "AI Analysis", created_at: new Date(Date.now() - 2 * 86400000).toISOString(), is_starred: false },
    { id: 1003, text: "Consider the 50-30-20 budgeting rule: 50% of income for needs (rent, groceries, EMIs), 30% for wants (dining, entertainment, shopping), and 20% for savings and investments. This creates a healthy financial structure.", type: "starred_chat", source: "AI Chat", created_at: new Date(Date.now() - 3 * 86400000).toISOString(), is_starred: false },
    { id: 1004, text: "To improve your CIBIL score: pay all EMIs and credit card bills on time, keep credit utilization below 30% of your limit, avoid multiple loan applications in a short period, and check your credit report every 6 months for errors.", type: "starred_chat", source: "AI Chat", created_at: new Date(Date.now() - 5 * 86400000).toISOString(), is_starred: true },
  ];

  function renderSampleSuggestions() {
    allSuggestions = SAMPLE_SUGGESTIONS;
    updateLimitNotice();
    renderSuggestions(SAMPLE_SUGGESTIONS);
    document.getElementById('empty-state').style.display = 'none';
  }

  function formatDate(dateString) {
    if (!dateString) return 'Recently';

    const date = new Date(dateString);
    if (Number.isNaN(date.getTime())) return 'Recently';
    const now = new Date();

    const dateOnly = new Date(date.getFullYear(), date.getMonth(), date.getDate());
    const nowOnly = new Date(now.getFullYear(), now.getMonth(), now.getDate());

    const diffTime = nowOnly - dateOnly;
    const diffDays = Math.floor(diffTime / (1000 * 60 * 60 * 24));

    if (diffDays === 0) return 'Today';
    if (diffDays === 1) return 'Yesterday';
    if (diffDays < 7) return `${diffDays} days ago`;
    if (diffDays < 30) return `${Math.floor(diffDays / 7)} weeks ago`;
    if (diffDays < 365) return `${Math.floor(diffDays / 30)} months ago`;

    return date.toLocaleDateString('en-IN', { month: 'short', day: 'numeric', year: 'numeric' });
  }

  function formatSource(source) {
    if (!source) return 'General';

    const sourceMap = {
      'ai_chat': '💬 AI Chat',
      'registration_flow': '🎯 Onboarding',
      'ai_analysis': '📊 AI Analysis',
      'ai_recommendation': '✨ AI Recommendation',
      'manual': '📝 Manual'
    };

    return sourceMap[source] || source.replace(/_/g, ' ').replace(/\b\w/g, l => l.toUpperCase());
  }

  function getSourceClass(source) {
    if (source === 'ai_chat' || source === 'ai_analysis' || source === 'ai_recommendation') return 'ai';
    if (source === 'registration_flow') return 'flow';
    return 'manual';
  }

  function formatTextForDisplay(text) {
    if (!text) return '';

    let html = text;
    html = html.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    html = html.replace(/\*{3,}/g, '');
    html = html.replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>');
    html = html.replace(/(?<!\*)\*([^*\n]+)\*(?!\*)/g, '<em>$1</em>');
    html = html.replace(/^###\s+(.+)$/gm, '<div class="ai-h3">$1</div>');
    html = html.replace(/^##\s+(.+)$/gm, '<div class="ai-h2">$1</div>');
    html = html.replace(/^#\s+(.+)$/gm, '<div class="ai-h1">$1</div>');
    html = html.replace(/^(\d+)\.\s+(.+)$/gm, '<div class="ai-list-item"><span class="ai-list-num">$1.</span><span class="ai-list-text">$2</span></div>');
    html = html.replace(/^[•\-\*]\s+(.+)$/gm, '<div class="ai-list-item"><span class="ai-list-bullet">●</span><span class="ai-list-text">$1</span></div>');
    html = html.replace(/\n+/g, '<br>');
    html = html.replace(/(<br>\s*){2,}/g, '<br>');

    return html;
  }

  function formatSuggestionText(text) {
    if (!text) return '';

    let html = text;
    html = html.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    html = html.replace(/\*{3,}/g, '');
    html = html.replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>');
    html = html.replace(/(?<!\*)\*([^*\n]+)\*(?!\*)/g, '<em>$1</em>');
    html = html.replace(/^###\s+(.+)$/gm, '<div class="ai-h3">$1</div>');
    html = html.replace(/^##\s+(.+)$/gm, '<div class="ai-h2">$1</div>');
    html = html.replace(/^#\s+(.+)$/gm, '<div class="ai-h1">$1</div>');
    html = html.replace(/^(\d+)\.\s+(.+)$/gm, '<div class="ai-list-item"><span class="ai-list-num">$1.</span><span class="ai-list-text">$2</span></div>');
    html = html.replace(/^[•\-\*]\s+(.+)$/gm, '<div class="ai-list-item"><span class="ai-list-bullet">●</span><span class="ai-list-text">$1</span></div>');
    html = html.replace(/\n\n/g, '<div class="ai-para-break"></div>');
    html = html.replace(/\n/g, '<br>');

    return html;
  }

  function renderSuggestions(suggestions) {
    const container = document.getElementById('suggestions-container');

    if (suggestions.length === 0) {
      container.innerHTML = '';
      return;
    }

    container.innerHTML = suggestions.map(suggestion => {
      const icon = getSuggestionIcon(suggestion.type, suggestion.source);
      const badge = getSuggestionBadge(suggestion.type, suggestion.source);
      const previewText = truncateText(suggestion.text, 100);
      const sourceFormatted = formatSource(suggestion.source);
      const sourceClass = getSourceClass(suggestion.source);
      const formattedFullText = formatTextForDisplay(suggestion.text);

      return `
        <div class="suggestion-card" data-suggestion-id="${suggestion.id}">
          <div class="card-header" data-on-click="toggleExpand(${suggestion.id}, this)">
            <div class="card-icon ${getIconClass(suggestion.type, suggestion.source)}">${icon}</div>
            <div class="card-content">
              <span class="card-badge ${getBadgeClass(suggestion.type, suggestion.source)}">${esc(badge)}</span>
              <div class="card-text">${esc(previewText)}</div>
              <div class="card-meta">
                <span class="meta-item">📅 ${formatDate(suggestion.created_at_iso || suggestion.created_at)}</span>
                <span class="meta-dot">•</span>
                <span class="source-tag ${sourceClass}">${esc(sourceFormatted)}</span>
              </div>
            </div>
            <div class="card-actions" data-on-click="stop(event)">
              <button class="action-btn delete-btn" data-on-click="showDeleteModal(${suggestion.id})" title="Delete">
               🗑
              </button>
            </div>
          </div>
          <div class="expanded-content">
            <div class="full-text">${formattedFullText}</div>
            <div class="expand-footer">
              <button class="collapse-btn" data-on-click="toggleExpand(${suggestion.id}, this)">
                ↑ Show Less
              </button>
            </div>
          </div>
          <div class="expand-indicator">
            <span>Click to expand</span>
            <span>↓</span>
          </div>
        </div>
      `;
    }).join('');
  }

  function getSuggestionIcon(type, source) {
    if (type === 'ai_recommendation' || source === 'registration_flow') return '✨';
    if (type === 'ai_analysis') return '🔍';
    return '💡';
  }

  function getIconClass(type, source) {
    if (type === 'ai_recommendation' || source === 'registration_flow') return 'ai';
    if (type === 'ai_analysis') return 'ai';
    return 'general';
  }

  function getSuggestionBadge(type, source) {
    if (type === 'ai_recommendation' || source === 'registration_flow') return 'AI RECOMMENDATION';
    if (type === 'ai_analysis') return 'AI ANALYSIS';
    return 'GENERAL';
  }

  function getBadgeClass(type, source) {
    if (type === 'ai_recommendation' || source === 'registration_flow') return 'badge-ai';
    if (type === 'ai_analysis') return 'badge-ai';
    return 'badge-general';
  }

  function truncateText(text, maxLength) {
    if (!text) return '';
    let cleanText = text.replace(/\*\*(.*?)\*\*/g, '$1').replace(/\*(.*?)\*/g, '$1').replace(/#+\s+/g, '');
    if (cleanText.length <= maxLength) return cleanText;
    return cleanText.substring(0, maxLength) + '...';
  }

  function toggleExpand(suggestionId, element) {
    const card = element.closest('.suggestion-card');
    const isExpanded = card.classList.contains('expanded');

    document.querySelectorAll('.suggestion-card.expanded').forEach(c => {
      if (c !== card) c.classList.remove('expanded');
    });

    card.classList.toggle('expanded');
  }

  function showDeleteModal(suggestionId) {
    if (!currentUser) {
      showToast('⚠️', 'Log in to manage suggestions');
      return;
    }
    suggestionToDelete = suggestionId;
    document.getElementById('delete-modal').classList.add('open');
  }

  function closeDeleteModal() {
    suggestionToDelete = null;
    document.getElementById('delete-modal').classList.remove('open');
  }

  async function confirmDelete() {
    if (!suggestionToDelete) return;

    try {
      const response = await fetch(`${API}/suggestions/${suggestionToDelete}`, {
        method: 'DELETE'
      });

      if (response.ok) {
        allSuggestions = allSuggestions.filter(s => s.id !== suggestionToDelete);
        updateLimitNotice();
        renderSuggestions(allSuggestions);

        if (allSuggestions.length === 0) {
          document.getElementById('empty-state').style.display = 'block';
          document.getElementById('suggestions-container').innerHTML = '';
        }

        showToast('✅', 'Suggestion deleted');
      } else {
        showToast('❌', 'Failed to delete suggestion');
      }
    } catch (error) {
      console.error('Failed to delete suggestion:', error);
      showToast('❌', 'Failed to delete suggestion');
    }

    closeDeleteModal();
  }

  function showToast(icon, msg) {
    document.getElementById('toast-icon').textContent = icon;
    document.getElementById('toast-text').textContent = msg;
    const toast = document.getElementById('toast');
    toast.classList.add('show');
    setTimeout(() => toast.classList.remove('show'), 3200);
  }

  window.checkSuggestionLimit = function() {
    if (!canAddSuggestion()) {
      showLimitModal();
      return false;
    }
    return true;
  };

  window.shouldShowPopup = function() {
    return popupEnabled;
  };

  window.generateNewSuggestion = async function() {
    if (!currentUser) {
      showToast('⚠️', 'Please log in to get suggestions');
      return;
    }

    if (!canAddSuggestion()) {
      showLimitModal();
      return;
    }

    const btn = document.getElementById('get-suggestion-btn');
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<span class="btn-icon">⏳</span><span>Generating...</span>';
    }

    document.getElementById('generating-modal').classList.add('open');

    try {
      const fd = new FormData();
      fd.append('user_id', currentUser.id);

      const response = await fetch(`${API}/generate-suggestion`, {
        method: 'POST',
        body: fd
      });

      const data = await response.json();

      if (response.ok) {
        currentPopupSuggestion = data.suggestion;
        showAIPopup(data.suggestion);
      } else {
        showToast('❌', data.detail || 'Failed to generate suggestion');
      }
    } catch (error) {
      console.error('Failed to generate suggestion:', error);
      showToast('❌', 'Failed to generate suggestion');
    } finally {
      document.getElementById('generating-modal').classList.remove('open');
      if (btn) {
        btn.disabled = false;
        btn.innerHTML = '<span class="btn-icon">✨</span><span>Get Suggestion</span>';
      }
    }
  };

  function showAIPopup(suggestionText) {
    const popup = document.getElementById('ai-suggestion-popup');
    const textEl = document.getElementById('popup-suggestion-text');

    if (popup && textEl) {
      textEl.innerHTML = formatSuggestionText(suggestionText);
      popup.style.display = 'flex';
    }
  }

  window.closeAIPopup = function() {
    const popup = document.getElementById('ai-suggestion-popup');
    if (popup) {
      popup.style.display = 'none';
    }
  };

  window.saveCurrentPopupSuggestion = async function() {
    if (!currentUser) return;
    if (!currentPopupSuggestion) return;

    if (!canAddSuggestion()) {
      showLimitModal();
      return;
    }

    const saveBtn = document.getElementById('popup-save-btn');
    if (saveBtn) {
      saveBtn.disabled = true;
      saveBtn.innerHTML = '⏳ Saving...';
    }

    try {
      const fd = new FormData();
      fd.append('user_id', currentUser.id);
      fd.append('suggestion_text', currentPopupSuggestion);
      fd.append('suggestion_type', 'ai_recommendation');
      fd.append('source', 'manual');

      const response = await fetch(`${API}/save-suggestion`, {
        method: 'POST',
        body: fd
      });

      if (response.ok) {
        showToast('✅', 'Suggestion saved to your profile!');
        closeAIPopup();
        loadSuggestions();
      } else {
        const data = await response.json();
        showToast('❌', data.detail || 'Failed to save suggestion');
      }
    } catch (error) {
      showToast('❌', 'Failed to save suggestion');
    } finally {
      if (saveBtn) {
        saveBtn.disabled = false;
        saveBtn.innerHTML = '⭐ Save to Suggestions';
      }
    }
  };

  window.doLogout = function() {
    window.finaceAuth.logout();
  };

  window.toggleExpand = toggleExpand;
  window.showDeleteModal = showDeleteModal;
  window.closeDeleteModal = closeDeleteModal;
  window.confirmDelete = confirmDelete;

  function injectGuestBanner() {
    window.finaceUI?.showGuestBanner("You're viewing examples. Sign in to save and manage your own suggestions.");
  }

  document.addEventListener('DOMContentLoaded', () => {
    const logoutBtn = document.getElementById('sidebar-logout-btn');
    if (logoutBtn) logoutBtn.style.display = 'none';

    loadUser();

    const aiPopup = document.getElementById('ai-suggestion-popup');
    if (aiPopup) {
      aiPopup.addEventListener('click', function(e) {
        if (e.target === this) closeAIPopup();
      });
    }

    document.getElementById('delete-modal').addEventListener('click', function(e) {
      if (e.target === this) closeDeleteModal();
    });

    document.getElementById('limit-modal').addEventListener('click', function(e) {
      if (e.target === this) closeLimitModal();
    });

    document.addEventListener('keydown', function(e) {
      if (e.key === 'Escape') {
        closeDeleteModal();
        closeLimitModal();
        closeAIPopup();
      }
    });
  });
})();

// What the page's data-on-* attributes may call.
FinaceActions.expose({
  closeAIPopup, closeDeleteModal, closeLimitModal, confirmDelete, doLogout, generateNewSuggestion,
  saveCurrentPopupSuggestion, showDeleteModal, toggleExpand, togglePopupEnabled
});
