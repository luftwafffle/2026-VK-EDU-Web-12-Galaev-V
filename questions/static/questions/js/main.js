(function () {
    'use strict';

    function getCookie(name) {
        if (!document.cookie) {
            return null;
        }
        const cookies = document.cookie.split(';');
        for (let i = 0; i < cookies.length; i += 1) {
            const cookie = cookies[i].trim();
            if (cookie.startsWith(name + '=')) {
                return decodeURIComponent(cookie.substring(name.length + 1));
            }
        }
        return null;
    }

    function getCsrfToken() {
        const fromCookie = getCookie('csrftoken');
        if (fromCookie) {
            return fromCookie;
        }
        const meta = document.querySelector('meta[name="csrf-token"]');
        if (meta && meta.content && meta.content !== 'NOTPROVIDED') {
            return meta.content;
        }
        const hiddenInput = document.querySelector('input[name="csrfmiddlewaretoken"]');
        return hiddenInput ? hiddenInput.value : '';
    }

    function showToast(message, variant) {
        const container = document.getElementById('ajax-toast-container');
        if (!container) {
            window.alert(message);
            return;
        }
        const toast = document.createElement('div');
        toast.className = 'ajax-toast ' + (variant === 'success' ? 'ajax-toast-success' : 'ajax-toast-error');
        toast.setAttribute('role', 'alert');
        toast.textContent = message;
        container.appendChild(toast);

        window.setTimeout(function () {
            toast.classList.add('ajax-toast-hide');
            window.setTimeout(function () {
                if (toast.parentNode) {
                    toast.parentNode.removeChild(toast);
                }
            }, 250);
        }, 4500);
    }

    function redirectToLogin() {
        const loginUrl = document.body.dataset.loginUrl || '/login/';
        const currentPath = window.location.pathname + window.location.search + window.location.hash;
        const separator = loginUrl.includes('?') ? '&' : '?';
        window.location.href = loginUrl + separator + 'next=' + encodeURIComponent(currentPath);
    }

    async function postAjax(url, params) {
        const body = new URLSearchParams(params);
        let response;
        try {
            response = await window.fetch(url, {
                method: 'POST',
                credentials: 'same-origin',
                headers: {
                    'Content-Type': 'application/x-www-form-urlencoded;charset=UTF-8',
                    'X-CSRFToken': getCsrfToken(),
                    'X-Requested-With': 'XMLHttpRequest',
                    'Accept': 'application/json',
                },
                body: body.toString(),
            });
        } catch (_networkError) {
            return {
                ok: false,
                status: 0,
                error: 'Не удалось связаться с сервером. Проверьте подключение к сети.',
            };
        }

        let payload = null;
        try {
            payload = await response.json();
        } catch (_parseError) {
            payload = null;
        }

        if (response.status === 401) {
            return {
                ok: false,
                status: 401,
                error: (payload && payload.error) || 'Необходима авторизация.',
            };
        }

        if (!response.ok || !payload || !payload.ok) {
            let fallbackError = 'Произошла ошибка при обработке запроса.';
            if (response.status === 403) {
                fallbackError = 'Недостаточно прав или ошибка проверки CSRF-токена.';
            } else if (response.status === 405) {
                fallbackError = 'Неверный HTTP-метод запроса.';
            } else if (response.status === 400) {
                fallbackError = 'Переданы некорректные параметры.';
            }
            return {
                ok: false,
                status: response.status,
                error: (payload && payload.error) || fallbackError,
            };
        }

        return {
            ok: true,
            status: response.status,
            data: payload,
        };
    }

    // -------------------- Лайки / дизлайки и правильный ответ --------------------

    function updateVoteBox(box, targetType, newRating, userVote) {
        const ratingEl = box.querySelector('.js-rating-value');
        if (ratingEl) {
            ratingEl.textContent = String(newRating);
        }

        const noun = targetType === 'answer' ? 'этому ответу' : 'этому вопросу';
        const likeBtn = box.querySelector('.js-vote-btn[data-vote-type="like"]');
        const dislikeBtn = box.querySelector('.js-vote-btn[data-vote-type="dislike"]');

        if (likeBtn) {
            const isLiked = userVote === 1;
            likeBtn.disabled = isLiked;
            likeBtn.classList.toggle('vote-active', isLiked);
            likeBtn.title = isLiked ? 'Вы уже поставили лайк ' + noun : 'Нравится';
        }
        if (dislikeBtn) {
            const isDisliked = userVote === -1;
            dislikeBtn.disabled = isDisliked;
            dislikeBtn.classList.toggle('vote-active', isDisliked);
            dislikeBtn.title = isDisliked ? 'Вы уже поставили дизлайк ' + noun : 'Не нравится';
        }
    }

    async function handleVoteClick(btn) {
        const targetType = btn.dataset.voteTarget;
        const objectId = btn.dataset.id;
        const voteType = btn.dataset.voteType;
        const box = btn.closest('[data-vote-box]');
        if (!targetType || !objectId || !voteType || !box) {
            return;
        }
        if (box.dataset.loading === '1') {
            return;
        }

        const url = targetType === 'answer'
            ? document.body.dataset.answerVoteUrl
            : document.body.dataset.questionVoteUrl;
        if (!url) {
            return;
        }

        const buttons = Array.from(box.querySelectorAll('.js-vote-btn'));
        const prevDisabled = buttons.map(function (b) { return b.disabled; });
        box.dataset.loading = '1';
        buttons.forEach(function (b) { b.disabled = true; });

        const idField = targetType === 'answer' ? 'answer_id' : 'question_id';
        const params = { vote_type: voteType };
        params[idField] = objectId;

        const result = await postAjax(url, params);
        delete box.dataset.loading;

        if (result.status === 401) {
            redirectToLogin();
            return;
        }

        if (!result.ok) {
            buttons.forEach(function (b, idx) {
                b.disabled = prevDisabled[idx];
            });
            showToast(result.error, 'error');
            return;
        }

        const selector = '[data-vote-box="' + targetType + '"][data-object-id="' + objectId + '"]';
        document.querySelectorAll(selector).forEach(function (matchingBox) {
            updateVoteBox(matchingBox, targetType, result.data.rating, result.data.user_vote);
        });
    }

    async function handleCorrectToggle(checkbox) {
        const questionId = checkbox.dataset.questionId;
        const answerId = checkbox.dataset.answerId;
        const url = document.body.dataset.correctAnswerUrl;
        if (!questionId || !answerId || !url) {
            return;
        }

        const previousChecked = !checkbox.checked;
        checkbox.disabled = true;

        const result = await postAjax(url, {
            question_id: questionId,
            answer_id: answerId,
        });

        checkbox.disabled = false;

        if (result.status === 401) {
            checkbox.checked = previousChecked;
            redirectToLogin();
            return;
        }

        if (!result.ok) {
            checkbox.checked = previousChecked;
            showToast(result.error, 'error');
            return;
        }

        const isCorrect = Boolean(result.data.is_correct);
        const selectedAnswerId = String(result.data.answer_id);

        document.querySelectorAll('[data-answer-card]').forEach(function (card) {
            const cardId = card.dataset.answerCard;
            const active = isCorrect && cardId === selectedAnswerId;
            card.classList.toggle('best-answer', active);
            const cb = card.querySelector('.js-correct-answer');
            if (cb) {
                cb.checked = active;
            }
        });
    }

    document.addEventListener('click', function (event) {
        const voteBtn = event.target.closest('.js-vote-btn');
        if (voteBtn && !voteBtn.disabled) {
            event.preventDefault();
            handleVoteClick(voteBtn);
        }
    });

    document.addEventListener('change', function (event) {
        const correctCheckbox = event.target.closest('.js-correct-answer');
        if (correctCheckbox) {
            handleCorrectToggle(correctCheckbox);
        }
    });

    // -------------------- Полнотекстовый поиск с подсказками (debounce) --------------------

    function initFullTextSearch() {
        const searchRoot = document.getElementById('header-search');
        const input = document.getElementById('header-search-input');
        const dropdown = document.getElementById('search-suggestions');
        const searchBtn = document.getElementById('header-search-btn');
        const searchUrl = document.body.dataset.questionSearchUrl;

        if (!searchRoot || !input || !dropdown || !searchUrl) {
            return;
        }

        const DEBOUNCE_MS = 300;
        let debounceTimer = null;
        let activeController = null;
        let lastCompletedQuery = '';
        let activeIndex = -1;

        function hideDropdown() {
            dropdown.hidden = true;
            activeIndex = -1;
            updateActiveOption();
        }

        function showDropdown() {
            if (dropdown.childNodes.length > 0) {
                dropdown.hidden = false;
            }
        }

        function getOptionLinks() {
            return Array.from(dropdown.querySelectorAll('.search-suggestion-item'));
        }

        function updateActiveOption() {
            const items = getOptionLinks();
            items.forEach(function (el, idx) {
                el.classList.toggle('is-active', idx === activeIndex);
            });
        }

        function renderSuggestions(query, results) {
            dropdown.textContent = '';
            activeIndex = -1;

            if (!results || results.length === 0) {
                const emptyEl = document.createElement('div');
                emptyEl.className = 'search-suggestion-empty';
                emptyEl.textContent = 'По запросу «' + query + '» ничего не найдено';
                dropdown.appendChild(emptyEl);
                dropdown.hidden = false;
                return;
            }

            results.forEach(function (item) {
                const link = document.createElement('a');
                link.className = 'search-suggestion-item';
                link.href = item.url;
                link.setAttribute('role', 'option');

                const titleRow = document.createElement('div');
                titleRow.className = 'search-suggestion-header';

                const titleEl = document.createElement('span');
                titleEl.className = 'search-suggestion-title';
                titleEl.textContent = item.title;

                const metaEl = document.createElement('span');
                metaEl.className = 'search-suggestion-meta';
                const ratingPrefix = item.rating > 0 ? '+' + item.rating : String(item.rating);
                metaEl.textContent = ratingPrefix + ' · ' + item.answers_label;

                titleRow.appendChild(titleEl);
                titleRow.appendChild(metaEl);
                link.appendChild(titleRow);

                if (item.snippet) {
                    const snippetEl = document.createElement('div');
                    snippetEl.className = 'search-suggestion-snippet';
                    snippetEl.textContent = item.snippet;
                    link.appendChild(snippetEl);
                }

                dropdown.appendChild(link);
            });

            dropdown.hidden = false;
        }

        async function executeSearch(rawValue, force) {
            const query = (rawValue || '').trim();
            if (!query) {
                if (activeController) {
                    activeController.abort();
                    activeController = null;
                }
                lastCompletedQuery = '';
                dropdown.textContent = '';
                hideDropdown();
                return;
            }

            if (!force && query === lastCompletedQuery && dropdown.childNodes.length > 0) {
                showDropdown();
                return;
            }

            if (activeController) {
                activeController.abort();
            }
            const controller = new AbortController();
            activeController = controller;

            const requestUrl = searchUrl + '?q=' + encodeURIComponent(query);
            try {
                const response = await window.fetch(requestUrl, {
                    method: 'GET',
                    credentials: 'same-origin',
                    headers: {
                        'Accept': 'application/json',
                        'X-Requested-With': 'XMLHttpRequest',
                    },
                    signal: controller.signal,
                });
                if (!response.ok) {
                    return;
                }
                const payload = await response.json();
                if (controller.signal.aborted || !payload || !payload.ok) {
                    return;
                }
                lastCompletedQuery = query;
                renderSuggestions(query, payload.results);
            } catch (err) {
                if (err && err.name === 'AbortError') {
                    return;
                }
            } finally {
                if (activeController === controller) {
                    activeController = null;
                }
            }
        }

        input.addEventListener('input', function () {
            if (debounceTimer) {
                window.clearTimeout(debounceTimer);
                debounceTimer = null;
            }
            const value = input.value;
            if (!value.trim()) {
                executeSearch('', true);
                return;
            }
            debounceTimer = window.setTimeout(function () {
                debounceTimer = null;
                executeSearch(input.value, false);
            }, DEBOUNCE_MS);
        });

        input.addEventListener('focus', function () {
            if (input.value.trim() && dropdown.childNodes.length > 0) {
                showDropdown();
            }
        });

        input.addEventListener('keydown', function (event) {
            const items = getOptionLinks();
            if (event.key === 'Escape') {
                hideDropdown();
                return;
            }
            if (event.key === 'ArrowDown') {
                if (!dropdown.hidden && items.length > 0) {
                    event.preventDefault();
                    activeIndex = (activeIndex + 1) % items.length;
                    updateActiveOption();
                }
                return;
            }
            if (event.key === 'ArrowUp') {
                if (!dropdown.hidden && items.length > 0) {
                    event.preventDefault();
                    activeIndex = activeIndex <= 0 ? items.length - 1 : activeIndex - 1;
                    updateActiveOption();
                }
                return;
            }
            if (event.key === 'Enter') {
                event.preventDefault();
                if (!dropdown.hidden && activeIndex >= 0 && activeIndex < items.length) {
                    window.location.href = items[activeIndex].href;
                    return;
                }
                if (debounceTimer) {
                    window.clearTimeout(debounceTimer);
                    debounceTimer = null;
                }
                executeSearch(input.value, true);
            }
        });

        if (searchBtn) {
            searchBtn.addEventListener('click', function () {
                if (debounceTimer) {
                    window.clearTimeout(debounceTimer);
                    debounceTimer = null;
                }
                input.focus();
                executeSearch(input.value, true);
            });
        }

        document.addEventListener('click', function (event) {
            if (!searchRoot.contains(event.target)) {
                hideDropdown();
            }
        });
    }

    // -------------------- Real-time ответы через Centrifugo --------------------

    function appendTextWithLineBreaks(element, text) {
        const lines = String(text || '').split(/\r?\n/);
        lines.forEach(function (line, idx) {
            if (idx > 0) {
                element.appendChild(document.createElement('br'));
            }
            element.appendChild(document.createTextNode(line));
        });
    }

    function buildAnswerCardElement(data, options) {
        const answerId = String(data.id);
        const card = document.createElement('div');
        card.className = 'question realtime-answer-new' + (data.is_correct ? ' best-answer' : '');
        card.id = 'answer-' + answerId;
        card.dataset.answerCard = answerId;

        const info = document.createElement('div');
        info.className = 'question-info';

        const userInfo = document.createElement('div');
        userInfo.className = 'question-user-info';

        const avatar = document.createElement('img');
        avatar.className = 'question-user-pfp';
        avatar.src = data.author_avatar_url || options.defaultAvatarUrl;
        avatar.alt = 'users pfp';

        const username = document.createElement('span');
        username.className = 'question-username';
        username.textContent = data.author_name || '';

        userInfo.appendChild(avatar);
        userInfo.appendChild(username);

        const dateAndRating = document.createElement('div');
        dateAndRating.className = 'question-date-and-rating';

        const datetime = document.createElement('span');
        datetime.className = 'question-datetime';
        datetime.textContent = data.created_at || '';

        const ratingBox = document.createElement('div');
        ratingBox.className = 'question-rating btn-group btn-group-sm';
        ratingBox.dataset.voteBox = 'answer';
        ratingBox.dataset.objectId = answerId;

        const dislikeBtn = document.createElement('button');
        dislikeBtn.type = 'button';
        const ratingValueBtn = document.createElement('button');
        ratingValueBtn.type = 'button';
        ratingValueBtn.className = 'btn-solid theme-secondary disabled js-rating-value';
        ratingValueBtn.disabled = true;
        ratingValueBtn.textContent = String(typeof data.rating === 'number' ? data.rating : 0);
        const likeBtn = document.createElement('button');
        likeBtn.type = 'button';

        if (options.isAuthenticated) {
            dislikeBtn.className = 'theme-danger btn-subtle js-vote-btn';
            dislikeBtn.dataset.voteTarget = 'answer';
            dislikeBtn.dataset.id = answerId;
            dislikeBtn.dataset.voteType = 'dislike';
            dislikeBtn.title = 'Не нравится';
            dislikeBtn.textContent = '-';

            likeBtn.className = 'theme-success btn-subtle js-vote-btn';
            likeBtn.dataset.voteTarget = 'answer';
            likeBtn.dataset.id = answerId;
            likeBtn.dataset.voteType = 'like';
            likeBtn.title = 'Нравится';
            likeBtn.textContent = '+';
        } else {
            dislikeBtn.className = 'theme-danger btn-subtle';
            dislikeBtn.disabled = true;
            dislikeBtn.title = 'Войдите, чтобы оценить ответ';
            dislikeBtn.textContent = '-';

            ratingValueBtn.title = 'Рейтинг ответа';

            likeBtn.className = 'theme-success btn-subtle';
            likeBtn.disabled = true;
            likeBtn.title = 'Войдите, чтобы оценить ответ';
            likeBtn.textContent = '+';
        }

        ratingBox.appendChild(dislikeBtn);
        ratingBox.appendChild(ratingValueBtn);
        ratingBox.appendChild(likeBtn);

        dateAndRating.appendChild(datetime);
        dateAndRating.appendChild(ratingBox);

        info.appendChild(userInfo);
        info.appendChild(dateAndRating);

        const textEl = document.createElement('p');
        appendTextWithLineBreaks(textEl, data.text);

        const footer = document.createElement('div');
        footer.className = 'answer-footer';

        if (options.isQuestionAuthor) {
            const field = document.createElement('div');
            field.className = 'form-field';

            const checkbox = document.createElement('input');
            checkbox.type = 'checkbox';
            checkbox.id = 'check-' + answerId;
            checkbox.className = 'check js-correct-answer';
            checkbox.dataset.questionId = String(options.questionId);
            checkbox.dataset.answerId = answerId;
            checkbox.checked = Boolean(data.is_correct);
            checkbox.title = 'Отметить как правильный ответ';

            const label = document.createElement('label');
            label.setAttribute('for', 'check-' + answerId);
            label.textContent = 'Correct!';

            field.appendChild(checkbox);
            field.appendChild(label);
            footer.appendChild(field);
        } else if (data.is_correct) {
            const badge = document.createElement('div');
            badge.className = 'correct-badge';
            badge.title = 'Автор вопроса отметил этот ответ как правильный';
            badge.textContent = '✓ Correct!';
            footer.appendChild(badge);
        }

        card.appendChild(info);
        card.appendChild(textEl);
        card.appendChild(footer);

        return card;
    }

    function insertAnswerOnFirstPage(answersContainer, newCard, newRating) {
        const emptyState = answersContainer.querySelector('.empty-state');
        if (emptyState) {
            emptyState.remove();
        }

        const existingCards = Array.from(answersContainer.querySelectorAll('[data-answer-card]'));
        let insertBeforeNode = null;

        for (let i = 0; i < existingCards.length; i += 1) {
            const card = existingCards[i];
            if (card.classList.contains('best-answer')) {
                continue;
            }
            const ratingEl = card.querySelector('.js-rating-value');
            const cardRating = ratingEl ? Number(ratingEl.textContent) : 0;
            if (!Number.isNaN(cardRating) && cardRating < newRating) {
                insertBeforeNode = card;
                break;
            }
        }

        if (!insertBeforeNode) {
            insertBeforeNode = answersContainer.querySelector('nav');
        }

        if (insertBeforeNode) {
            answersContainer.insertBefore(newCard, insertBeforeNode);
        } else {
            answersContainer.appendChild(newCard);
        }
    }

    function showNonFirstPageAlert(data, state) {
        state.unseenCount += 1;
        const authorLabel = data.author_name ? ' от ' + data.author_name : '';
        const alertBox = document.getElementById('realtime-answers-alert-box');

        if (alertBox) {
            alertBox.textContent = '';
            const banner = document.createElement('div');
            banner.className = 'alert alert-info realtime-answer-alert';
            banner.setAttribute('role', 'alert');

            const messageSpan = document.createElement('span');
            if (state.unseenCount === 1) {
                messageSpan.textContent = 'Появился новый ответ' + authorLabel + '. ';
            } else {
                messageSpan.textContent = 'Появилось новых ответов: ' + state.unseenCount + '. ';
            }
            banner.appendChild(messageSpan);

            const link = document.createElement('a');
            link.href = data.page_url || window.location.pathname;
            link.className = 'realtime-answer-alert-link';
            link.textContent = 'Перейти к ответу';
            banner.appendChild(link);

            alertBox.appendChild(banner);
        }

        showToast('На этот вопрос появился новый ответ' + authorLabel + '!', 'success');
    }

    function initQuestionRealtime() {
        const answersContainer = document.getElementById('question-answers-list');
        if (!answersContainer || typeof window.Centrifuge !== 'function') {
            return;
        }

        const wsUrl = answersContainer.dataset.centrifugoWsUrl;
        const token = answersContainer.dataset.centrifugoToken;
        const channel = answersContainer.dataset.centrifugoChannel;
        if (!wsUrl || !token || !channel) {
            return;
        }

        const currentPage = Number(answersContainer.dataset.currentPage || '1');
        const options = {
            questionId: answersContainer.dataset.questionId,
            isAuthenticated: answersContainer.dataset.isAuthenticated === '1',
            isQuestionAuthor: answersContainer.dataset.isQuestionAuthor === '1',
            defaultAvatarUrl: answersContainer.dataset.defaultAvatarUrl || '',
        };
        const state = { unseenCount: 0 };

        const client = new window.Centrifuge(wsUrl, { token: token });
        const subscription = client.newSubscription(channel);

        subscription.on('publication', function (ctx) {
            const data = ctx && ctx.data;
            if (!data || !data.id) {
                return;
            }

            if (data.answers_label && options.questionId) {
                const counterLink = document.querySelector(
                    '#question-' + options.questionId + ' .question-answers a'
                );
                if (counterLink) {
                    counterLink.textContent = data.answers_label;
                }
            }

            if (currentPage !== 1) {
                showNonFirstPageAlert(data, state);
                return;
            }

            if (document.getElementById('answer-' + data.id)) {
                return;
            }

            const newRating = typeof data.rating === 'number' ? data.rating : 0;
            const card = buildAnswerCardElement(data, options);
            insertAnswerOnFirstPage(answersContainer, card, newRating);
        });

        subscription.subscribe();
        client.connect();
    }

    initFullTextSearch();
    initQuestionRealtime();
})();
