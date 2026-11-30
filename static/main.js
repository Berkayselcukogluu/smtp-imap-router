// SMTP Mail Panel - main JavaScript file

let textarea = null;
let notificationTimer = null;
let currentSessionId = window.activeSessionId || null;

const WELCOME_HTML = (
    'Hello! How can I help you? Use <strong>Send Bot Email</strong> in the bottom-right panel ' +
    'to generate incoming department traffic, or ask questions here about your routed emails. ' +
    'Every conversation is saved in your message history.'
);

const AI_AVATAR_SVG = `
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none">
        <path d="M12 3L14.5 8.5L20 11L14.5 13.5L12 19L9.5 13.5L4 11L9.5 8.5L12 3Z" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/>
    </svg>
`;

document.addEventListener('DOMContentLoaded', function() {
    initializeApp();
});

function initializeApp() {
    textarea = document.getElementById('chat_bot');

    initializeMailRowHandlers();
    initializeChatHandlers();
    initializeHistoryHandlers();
    initializeSuggestionChips();
    initializeSearchHandlers();
    initializeBotSimulatorHandlers();

    if (Array.isArray(window.initialMessages) && window.initialMessages.length > 0) {
        renderConversationMessages(window.initialMessages);
    }
}

// Department and mail type navigation
function changeDepartment(dept) {
    if (dept === 'Home') {
        window.location.href = '/smtp?dept=Home';
    } else {
        const currentType = window.mailType || 'incoming';
        window.location.href = '/smtp?dept=' + encodeURIComponent(dept) + '&type=' + currentType;
    }
}

function changeMailType(dept, type) {
    window.location.href = '/smtp?dept=' + encodeURIComponent(dept) + '&type=' + type;
}

// --- Persistent Chat History --------------------------------------------------

function initializeHistoryHandlers() {
    const newChatBtn = document.getElementById('new-chat-btn');
    const clearHistoryBtn = document.getElementById('clear-history-btn');
    const historyList = document.getElementById('chat-history-list');

    if (newChatBtn) {
        newChatBtn.addEventListener('click', startNewChat);
    }

    if (clearHistoryBtn) {
        clearHistoryBtn.addEventListener('click', clearAllHistory);
    }

    if (historyList) {
        historyList.addEventListener('click', function(e) {
            const deleteBtn = e.target.closest('[data-delete-session]');
            if (deleteBtn) {
                e.stopPropagation();
                const idToDelete = parseInt(deleteBtn.getAttribute('data-delete-session'), 10);
                if (!Number.isNaN(idToDelete)) {
                    deleteChatSession(idToDelete);
                }
                return;
            }

            const selectBtn = e.target.closest('[data-select-session]');
            if (selectBtn) {
                const sessionId = parseInt(selectBtn.getAttribute('data-select-session'), 10);
                if (!Number.isNaN(sessionId)) {
                    loadChatSession(sessionId);
                }
            }
        });
    }
}

function startNewChat() {
    currentSessionId = null;
    resetMessagesToWelcome();
    highlightActiveSession(null);
    updateHistoryUrl(null);
    if (textarea) {
        textarea.focus();
    }
}

function resetMessagesToWelcome() {
    const messagesArea = document.getElementById('chat-messages');
    if (!messagesArea) {
        return;
    }
    messagesArea.innerHTML = `
        <div class="ai-response-card" id="welcome-card">
            <div class="ai-avatar" aria-hidden="true">${AI_AVATAR_SVG}</div>
            <div class="ai-message">${WELCOME_HTML}</div>
        </div>
    `;
}

function renderConversationMessages(messages) {
    resetMessagesToWelcome();
    messages.forEach(msg => {
        if (msg.role === 'user') {
            addUserMessage(msg.content);
        } else {
            addAIResponse(msg.content);
        }
    });
}

function renderHistoryList(sessions, activeId) {
    const historyList = document.getElementById('chat-history-list');
    const clearBtn = document.getElementById('clear-history-btn');
    if (!historyList) {
        return;
    }

    if (!sessions || sessions.length === 0) {
        historyList.innerHTML = `
            <div class="history-empty" id="history-empty">
                No saved conversations yet. Ask a question to save your chat history.
            </div>
        `;
        if (clearBtn) {
            clearBtn.classList.add('hidden');
        }
        return;
    }

    if (clearBtn) {
        clearBtn.classList.remove('hidden');
    }

    historyList.innerHTML = sessions
        .map(s => {
            const isActive = s.id === activeId ? 'active' : '';
            return `
                <div class="history-item ${isActive}" data-session-id="${s.id}">
                    <button type="button" class="history-item-select" data-select-session="${s.id}">
                        <span class="history-item-title">${escapeHtml(s.title)}</span>
                        <span class="history-item-meta">${escapeHtml(s.updated_at || '')} | ${s.message_count || 0} msgs</span>
                    </button>
                    <button type="button" class="history-delete-btn" data-delete-session="${s.id}" title="Delete conversation">&times;</button>
                </div>
            `;
        })
        .join('');
}

function highlightActiveSession(sessionId) {
    const items = document.querySelectorAll('.history-item');
    items.forEach(item => {
        const id = parseInt(item.getAttribute('data-session-id'), 10);
        item.classList.toggle('active', id === sessionId);
    });
}

function updateHistoryUrl(sessionId) {
    if (!window.history || !window.history.replaceState) {
        return;
    }
    const url = sessionId ? `/smtp?dept=Home&session=${sessionId}` : '/smtp?dept=Home&new=1';
    window.history.replaceState({}, '', url);
}

function loadChatSession(sessionId) {
    fetch(`/chat/sessions/${sessionId}`)
        .then(async response => {
            const data = await response.json();
            if (!response.ok) {
                throw new Error(data.error || 'Could not load conversation.');
            }
            return data;
        })
        .then(data => {
            currentSessionId = data.session.id;
            renderConversationMessages(data.messages || []);
            highlightActiveSession(currentSessionId);
            updateHistoryUrl(currentSessionId);
        })
        .catch(error => {
            console.error('Load session error:', error);
            showEmailNotification(error.message || 'Could not load conversation.', 'History Error');
        });
}

function deleteChatSession(sessionId) {
    fetch(`/chat/sessions/${sessionId}`, { method: 'DELETE' })
        .then(response => {
            if (!response.ok) {
                throw new Error('Could not delete conversation.');
            }
            return fetch('/chat/sessions');
        })
        .then(response => response.json())
        .then(data => {
            const remaining = data.sessions || [];
            if (currentSessionId === sessionId) {
                if (remaining.length > 0) {
                    loadChatSession(remaining[0].id);
                } else {
                    startNewChat();
                }
            }
            renderHistoryList(remaining, currentSessionId);
        })
        .catch(error => {
            console.error('Delete session error:', error);
        });
}

function clearAllHistory() {
    fetch('/chat/sessions', { method: 'DELETE' })
        .then(response => {
            if (!response.ok) {
                throw new Error('Could not clear history.');
            }
            currentSessionId = null;
            renderHistoryList([], null);
            resetMessagesToWelcome();
            updateHistoryUrl(null);
        })
        .catch(error => {
            console.error('Clear history error:', error);
        });
}

// --- Bot Email Simulator Controls ---------------------------------------------

function initializeBotSimulatorHandlers() {
    const quickBotBtn = document.getElementById('send-bot-mail-btn');
    const openModalBtn = document.getElementById('open-custom-bot-btn');
    const closeModalBtn = document.getElementById('close-custom-bot-btn');
    const modalOverlay = document.getElementById('bot-mail-modal');
    const loadSampleBtn = document.getElementById('load-bot-sample-btn');
    const customForm = document.getElementById('custom-bot-form');

    if (quickBotBtn) {
        quickBotBtn.addEventListener('click', function() {
            dispatchBotEmail({ mode: 'random' });
        });
    }

    if (openModalBtn && modalOverlay) {
        openModalBtn.addEventListener('click', function() {
            modalOverlay.classList.remove('hidden');
            const subjectInput = document.getElementById('bot-subject-input');
            const bodyInput = document.getElementById('bot-body-input');
            if (subjectInput && bodyInput && !subjectInput.value.trim() && !bodyInput.value.trim()) {
                loadRandomBotSample();
            } else if (subjectInput) {
                subjectInput.focus();
            }
        });
    }

    if (closeModalBtn && modalOverlay) {
        closeModalBtn.addEventListener('click', closeBotModal);
    }

    if (modalOverlay) {
        modalOverlay.addEventListener('click', function(e) {
            if (e.target === modalOverlay) {
                closeBotModal();
            }
        });
    }

    document.addEventListener('keydown', function(e) {
        if (e.key === 'Escape' && modalOverlay && !modalOverlay.classList.contains('hidden')) {
            closeBotModal();
        }
    });

    if (loadSampleBtn) {
        loadSampleBtn.addEventListener('click', loadRandomBotSample);
    }

    if (customForm) {
        customForm.addEventListener('submit', function(e) {
            e.preventDefault();
            const sender = document.getElementById('bot-sender-input').value.trim();
            const subject = document.getElementById('bot-subject-input').value.trim();
            const body = document.getElementById('bot-body-input').value.trim();
            dispatchBotEmail({ mode: 'custom', sender: sender, subject: subject, body: body }, true);
        });
    }
}

function closeBotModal() {
    const modalOverlay = document.getElementById('bot-mail-modal');
    if (modalOverlay) {
        modalOverlay.classList.add('hidden');
    }
}

function loadRandomBotSample() {
    const loadBtn = document.getElementById('load-bot-sample-btn');
    if (loadBtn) {
        loadBtn.disabled = true;
        loadBtn.textContent = 'Loading...';
    }

    fetch('/bot-mail-sample')
        .then(response => response.json())
        .then(data => {
            document.getElementById('bot-sender-input').value = data.sender || 'customer@client.local';
            document.getElementById('bot-subject-input').value = data.subject || '';
            document.getElementById('bot-body-input').value = data.body || '';
        })
        .catch(error => {
            console.error('Failed to load sample:', error);
        })
        .finally(() => {
            if (loadBtn) {
                loadBtn.disabled = false;
                loadBtn.textContent = 'Load Random Sample';
            }
        });
}

function setBotButtonsBusy(isBusy) {
    const quickBotBtn = document.getElementById('send-bot-mail-btn');
    const quickLabel = document.getElementById('send-bot-mail-label');
    const customSubmitBtn = document.getElementById('submit-custom-bot-btn');

    if (quickBotBtn) {
        quickBotBtn.disabled = isBusy;
    }
    if (quickLabel) {
        quickLabel.textContent = isBusy ? 'Routing Email...' : 'Send Bot Email';
    }
    if (customSubmitBtn) {
        customSubmitBtn.disabled = isBusy;
        customSubmitBtn.textContent = isBusy ? 'Routing Email...' : 'Send Through Router';
    }
}

function dispatchBotEmail(payload, fromModal = false) {
    setBotButtonsBusy(true);

    fetch('/send-bot-mail', {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
        },
        body: JSON.stringify(payload),
    })
        .then(async response => {
            const data = await response.json();
            if (!response.ok) {
                throw new Error(data.error || `HTTP error ${response.status}`);
            }
            return data;
        })
        .then(data => {
            if (fromModal) {
                closeBotModal();
                document.getElementById('bot-subject-input').value = '';
                document.getElementById('bot-body-input').value = '';
            }

            if (data.status === 'duplicate') {
                showEmailNotification(
                    `Subject "${data.subject}" from ${data.sender} was skipped because an identical email arrived recently.`,
                    'Duplicate Email Skipped'
                );
                return;
            }

            const deptUrl = '/smtp?dept=' + encodeURIComponent(data.department) + '&type=incoming';
            showEmailNotification(
                `From ${data.sender} | "${data.subject}" -> Auto-reply recorded & forwarded to ${data.department_recipient}.`,
                `Routed to ${data.department} Department`,
                deptUrl,
                `Open ${data.department} Records`
            );

            if (
                window.selectedDept &&
                window.selectedDept !== 'Home' &&
                (window.selectedDept === 'General' || window.selectedDept === data.department)
            ) {
                setTimeout(() => {
                    window.location.reload();
                }, 1400);
            }
        })
        .catch(error => {
            console.error('Bot email error:', error);
            showEmailNotification(error.message || 'Could not process the simulated email.', 'Bot Email Failed');
        })
        .finally(() => {
            setBotButtonsBusy(false);
        });
}

// --- Mail Table Accordion & Search --------------------------------------------

function initializeMailRowHandlers() {
    const mailRows = document.querySelectorAll('.mail-row');
    mailRows.forEach(row => {
        row.addEventListener('click', function() {
            const mailId = this.getAttribute('data-id');
            const mailType = this.getAttribute('data-type');
            const detailsRow = document.getElementById('details-' + mailId);
            const loadingSpinner = detailsRow.querySelector('.loading-spinner');
            const contentDiv = detailsRow.querySelector('.mail-full-content');

            const allDetailsRows = document.querySelectorAll('.mail-details-row');
            allDetailsRows.forEach(otherRow => {
                if (otherRow.id !== 'details-' + mailId) {
                    otherRow.style.display = 'none';
                    otherRow.classList.remove('expanded');
                }
            });

            if (detailsRow.style.display === 'none' || !detailsRow.classList.contains('expanded')) {
                detailsRow.style.display = 'table-row';
                loadingSpinner.style.display = 'flex';
                contentDiv.innerHTML = '';

                const formData = new FormData();
                formData.append('id', mailId);
                formData.append('type', mailType);

                fetch('/get-mail-details', {
                    method: 'POST',
                    body: formData
                })
                .then(response => {
                    if (!response.ok) {
                        throw new Error(`HTTP error! status: ${response.status}`);
                    }
                    return response.json();
                })
                .then(data => {
                    loadingSpinner.style.display = 'none';

                    if (data.content && data.content.trim() !== '') {
                        contentDiv.innerHTML = '<pre>' + escapeHtml(data.content) + '</pre>';
                    } else {
                        contentDiv.innerHTML = '<div class="error-message">No content was found for this email, or it is empty.</div>';
                    }

                    setTimeout(() => {
                        detailsRow.classList.add('expanded');
                    }, 10);
                })
                .catch(error => {
                    console.error('Error:', error);
                    loadingSpinner.style.display = 'none';
                    contentDiv.innerHTML = '<div class="error-message">An error occurred while loading the content.</div>';
                });

            } else {
                detailsRow.classList.remove('expanded');
                setTimeout(() => {
                    detailsRow.style.display = 'none';
                }, 250);
            }
        });
    });
}

function initializeChatHandlers() {
    if (textarea) {
        textarea.addEventListener('input', function() {
            this.style.height = 'auto';
            this.style.height = Math.min(this.scrollHeight, 120) + 'px';
        });

        textarea.addEventListener('keydown', function(e) {
            if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                sendMessage();
            }
        });
    }

    const sendBtn = document.querySelector('.animated-send-btn');
    if (sendBtn) {
        sendBtn.addEventListener('click', sendMessage);
    }
}

function initializeSuggestionChips() {
    const suggestionChips = document.querySelectorAll('.suggestion-chip');
    suggestionChips.forEach(chip => {
        chip.addEventListener('click', function() {
            const text = this.textContent.trim();
            if (textarea) {
                textarea.value = text;
                textarea.focus();
                textarea.dispatchEvent(new Event('input'));
            }
        });
    });
}

function initializeSearchHandlers() {
    const searchInput = document.getElementById('id-search');
    const clearBtn = document.getElementById('clear-search');

    if (searchInput) {
        searchInput.addEventListener('input', function() {
            const hasValue = this.value.trim().length > 0;
            clearBtn.classList.toggle('show', hasValue);
            performSearch(this.value.trim());
        });

        if (clearBtn) {
            clearBtn.addEventListener('click', function() {
                searchInput.value = '';
                clearBtn.classList.remove('show');
                performSearch('');
                searchInput.focus();
            });
        }

        updateSearchPlaceholder();
    }
}

function performSearch(searchTerm) {
    const mailRows = document.querySelectorAll('.mail-row');
    let visibleRowCount = 0;

    const existingInfo = document.querySelector('.search-results-info');
    if (existingInfo) {
        existingInfo.remove();
    }

    mailRows.forEach(row => {
        const idCell = row.querySelector('td:first-child');
        if (idCell) {
            const idValue = idCell.textContent.trim();

            if (searchTerm === '' || idValue.includes(searchTerm)) {
                row.classList.remove('hidden');
                row.classList.add('show');
                visibleRowCount++;
            } else {
                row.classList.add('hidden');
                row.classList.remove('show');

                const mailId = row.getAttribute('data-id');
                const detailsRow = document.getElementById('details-' + mailId);
                if (detailsRow) {
                    detailsRow.style.display = 'none';
                    detailsRow.classList.remove('expanded');
                }
            }
        }
    });

    if (searchTerm !== '') {
        showSearchResultsInfo(searchTerm, visibleRowCount, mailRows.length);
    }
}

function showSearchResultsInfo(searchTerm, visibleCount, totalCount) {
    const mailTable = document.getElementById('mail-table');
    const tableContainer = mailTable.parentElement;

    const infoDiv = document.createElement('div');
    infoDiv.className = 'search-results-info show';

    const mailType = window.mailType || 'incoming';
    const idType = mailType === 'incoming' ? 'incoming email ID' : 'outgoing email ID';
    const safeTerm = escapeHtml(searchTerm);

    if (visibleCount === 0) {
        infoDiv.classList.add('empty');
        infoDiv.innerHTML = `
            <span>
                No results found for ${idType} "${safeTerm}" among ${totalCount} records.
            </span>
        `;
    } else if (visibleCount === 1) {
        infoDiv.classList.add('match');
        infoDiv.innerHTML = `
            <span>
                1 result found for ${idType} "${safeTerm}".
            </span>
        `;
    } else {
        infoDiv.classList.add('info');
        infoDiv.innerHTML = `
            <span>
                ${visibleCount} results found containing ${idType} "${safeTerm}" (out of ${totalCount} records).
            </span>
        `;
    }

    tableContainer.parentNode.insertBefore(infoDiv, tableContainer);
}

function updateSearchPlaceholder() {
    const searchInput = document.getElementById('id-search');
    if (searchInput) {
        const mailType = window.mailType || 'incoming';
        const idType = mailType === 'incoming' ? 'incoming ID' : 'outgoing ID';
        searchInput.placeholder = `Search by ${idType}...`;
    }
}

// --- Chat Sending & Rendering -------------------------------------------------

function sendMessage() {
    if (!textarea) {
        return;
    }
    const message = textarea.value.trim();
    if (!message) {
        return;
    }

    addUserMessage(message);

    textarea.value = '';
    textarea.style.height = 'auto';

    showLoadingMessage();

    fetch('/chat', {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
        },
        body: JSON.stringify({
            message: message,
            session_id: currentSessionId,
        })
    })
    .then(response => response.json())
    .then(data => {
        removeLoadingMessage();
        if (data.error) {
            addAIResponse(`Error: ${data.error}`);
            return;
        }
        if (data.session_id) {
            currentSessionId = data.session_id;
            updateHistoryUrl(currentSessionId);
        }
        if (Array.isArray(data.sessions)) {
            renderHistoryList(data.sessions, currentSessionId);
        }
        addAIResponse(data.response);
    })
    .catch(error => {
        removeLoadingMessage();
        console.error('Chat error:', error);
        addAIResponse('Sorry, we are experiencing a connection problem right now. Please try again.');
    });
}

function addUserMessage(message) {
    const messagesArea = document.getElementById('chat-messages');
    if (!messagesArea) {
        return;
    }
    const messageCard = document.createElement('div');
    messageCard.className = 'user-message-card';
    messageCard.innerHTML = `
        <div class="user-message">${escapeHtml(message)}</div>
    `;
    messagesArea.appendChild(messageCard);
    messagesArea.scrollTop = messagesArea.scrollHeight;
}

function renderMarkdown(markdown) {
    const rawHtml = (window.marked ? marked.parse(markdown || '') : escapeHtml(markdown || ''));
    return window.DOMPurify ? DOMPurify.sanitize(rawHtml) : escapeHtml(markdown || '');
}

function addAIResponse(response) {
    const messagesArea = document.getElementById('chat-messages');
    if (!messagesArea) {
        return;
    }
    const responseCard = document.createElement('div');
    responseCard.className = 'ai-response-card';

    const htmlResponse = renderMarkdown(response);

    responseCard.innerHTML = `
        <div class="ai-avatar" aria-hidden="true">${AI_AVATAR_SVG}</div>
        <div class="ai-message">${htmlResponse}</div>
    `;
    messagesArea.appendChild(responseCard);
    messagesArea.scrollTop = messagesArea.scrollHeight;
}

function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

function showLoadingMessage() {
    const messagesArea = document.getElementById('chat-messages');
    if (!messagesArea) {
        return;
    }
    const loadingCard = document.createElement('div');
    loadingCard.className = 'ai-response-card loading-message';
    loadingCard.id = 'loading-message';
    loadingCard.innerHTML = `
        <div class="ai-avatar" aria-hidden="true">${AI_AVATAR_SVG}</div>
        <div class="ai-message">
            <div class="typing-indicator">
                <span></span>
                <span></span>
                <span></span>
            </div>
            Analyzing your data...
        </div>
    `;
    messagesArea.appendChild(loadingCard);
    messagesArea.scrollTop = messagesArea.scrollHeight;
}

function removeLoadingMessage() {
    const loadingMessage = document.getElementById('loading-message');
    if (loadingMessage) {
        loadingMessage.remove();
    }
}

// --- Toast Notifications ------------------------------------------------------

function showEmailNotification(
    message = 'You have received a new email message',
    title = 'New Email',
    actionUrl = '',
    actionLabel = 'Open Department'
) {
    const notification = document.getElementById('email-notification');
    const titleElement = document.getElementById('notification-title');
    const messageElement = document.getElementById('notification-message');
    const actionLink = document.getElementById('notification-action-link');

    if (titleElement) {
        titleElement.textContent = title;
    }
    if (messageElement) {
        messageElement.textContent = message;
    }
    if (actionLink) {
        if (actionUrl) {
            actionLink.href = actionUrl;
            actionLink.textContent = actionLabel;
            actionLink.classList.remove('hidden');
        } else {
            actionLink.classList.add('hidden');
        }
    }

    notification.classList.remove('hidden');
    notification.classList.add('show');

    if (notificationTimer) {
        clearTimeout(notificationTimer);
    }
    notificationTimer = setTimeout(() => {
        hideEmailNotification();
    }, 8000);
}

function hideEmailNotification() {
    const notification = document.getElementById('email-notification');
    notification.classList.remove('show');
    notification.classList.add('hidden');
}

window.changeDepartment = changeDepartment;
window.changeMailType = changeMailType;
window.showEmailNotification = showEmailNotification;
window.hideEmailNotification = hideEmailNotification;
