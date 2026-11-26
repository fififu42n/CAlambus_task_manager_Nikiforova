from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Case, F, IntegerField, Value, When
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import TaskForm
from .models import Task

FILTERS = {
    "all": "Все",
    "active": "Активные",
    "done": "Выполненные",
    "overdue": "Просроченные",
}


def index(request):
    """Главная страница, доступна всем."""
    return render(request, "tasks/index.html")


@login_required
def task_list(request):
    """Список задач ТОЛЬКО текущего пользователя.

    Порядок: невыполненные первыми, затем приоритет (высокий -> низкий),
    затем ближайший срок, задачи без срока в конце, затем дата создания.
    """
    tasks = Task.objects.filter(owner=request.user)

    current = request.GET.get("filter", "all")
    if current not in FILTERS:
        current = "all"
    if current == "active":
        tasks = tasks.filter(completed=False)
    elif current == "done":
        tasks = tasks.filter(completed=True)
    elif current == "overdue":
        tasks = tasks.filter(completed=False, due_date__lt=timezone.now())

    priority_rank = Case(
        When(priority=Task.Priority.HIGH, then=Value(0)),
        When(priority=Task.Priority.NORMAL, then=Value(1)),
        default=Value(2),
        output_field=IntegerField(),
    )
    tasks = tasks.annotate(priority_rank=priority_rank).order_by(
        "completed",
        "priority_rank",
        F("due_date").asc(nulls_last=True),
        "date_added",
        "id",
    )

    context = {"tasks": tasks, "filters": FILTERS, "current_filter": current}
    return render(request, "tasks/task_list.html", context)


@login_required
def task_new(request):
    """Создание задачи. Владелец всегда request.user."""
    if request.method != "POST":
        form = TaskForm()
    else:
        form = TaskForm(data=request.POST)
        if form.is_valid():
            task = form.save(commit=False)
            task.owner = request.user
            task.save()
            messages.success(request, "Задача создана.")
            return redirect("tasks:list")
    return render(
        request,
        "tasks/task_form.html",
        {"form": form, "title": "Новая задача", "submit_label": "Создать"},
    )


@login_required
def task_edit(request, task_id):
    """Редактирование. Чужая задача -> 404."""
    task = get_object_or_404(Task, id=task_id, owner=request.user)
    if request.method != "POST":
        form = TaskForm(instance=task)
    else:
        form = TaskForm(instance=task, data=request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Изменения сохранены.")
            return redirect("tasks:list")
    return render(
        request,
        "tasks/task_form.html",
        {
            "form": form,
            "task": task,
            "title": "Редактирование задачи",
            "submit_label": "Сохранить",
        },
    )


@login_required
def task_delete(request, task_id):
    """GET показывает страницу подтверждения, удаляет только POST."""
    task = get_object_or_404(Task, id=task_id, owner=request.user)
    if request.method == "POST":
        task.delete()
        messages.success(request, "Задача удалена.")
        return redirect("tasks:list")
    return render(request, "tasks/task_confirm_delete.html", {"task": task})


@login_required
@require_POST
def task_toggle(request, task_id):
    """Отметить выполненной / вернуть в работу (только POST)."""
    task = get_object_or_404(Task, id=task_id, owner=request.user)
    task.completed = not task.completed
    task.save(update_fields=["completed"])
    if task.completed:
        messages.success(request, "Задача отмечена выполненной.")
    else:
        messages.info(request, "Задача возвращена в работу.")
    return redirect("tasks:list")
