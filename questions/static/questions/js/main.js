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
        toast.textContent = message;
        container.appendChild(toast);

        window.setTimeout(function () {
            toast.classList.add('ajax-toast-hide');
            window.setTimeout(function () {
                if (toast.parentNode) {
                    toast.parentNode.removeChild(toast);
                }
            }, 250);
        }, 4000);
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

        // Обновляем все виджеты этого же объекта на странице (на случай дублирования).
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
})();
