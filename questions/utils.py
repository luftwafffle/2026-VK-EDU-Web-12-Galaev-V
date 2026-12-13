from django.core.paginator import Paginator
from django.http import Http404


def paginate(objects_list, request, per_page=20):
    """
    Пагинация для любых списков / QuerySet-ов.

    - ?page=abc или ?page=0  -> 404 (некорректный номер страницы);
    - ?page=999999           -> 404 (страницы не существует);
    - пустой список          -> одна пустая страница (для состояния пустоты).
    """
    paginator = Paginator(objects_list, per_page, allow_empty_first_page=True)
    raw_page = request.GET.get('page', '1')
    try:
        number = int(raw_page)
    except (TypeError, ValueError):
        raise Http404('Некорректный номер страницы')
    if number < 1 or number > paginator.num_pages:
        raise Http404('Такой страницы нет')
    page_obj = paginator.page(number)
    page_obj.elided_range = paginator.get_elided_page_range(number, on_each_side=2, on_ends=1)
    return page_obj
