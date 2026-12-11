from functools import wraps
from itertools import chain
from uuid import UUID

from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import content_disposition_header
from django.utils.text import slugify
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods

from .geometry import COORDINATE_SYSTEM
from .markdown import journal
from .models import JournalImage, Place, Route
from .note_export import inline_text, record_markdown


User = get_user_model()
RECORDS = {"places": (Place, "地点"), "routes": (Route, "路线")}


class CreateUserForm(UserCreationForm):
    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "first_name", "last_name", "email")
        labels = {"username": "用户名", "first_name": "名", "last_name": "姓", "email": "电子邮箱"}
        help_texts = {"username": "可使用字母、数字与 @ . + - _，最多 150 个字符。"}


def staff_page(view):
    @never_cache
    @login_required
    @wraps(view)
    def protected(request, *args, **kwargs):
        if not (request.user.is_active and request.user.is_staff):
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return protected


def records_for(user, model):
    return model.objects.filter(owner=user, coordinate_system=COORDINATE_SYSTEM)


def record_for(user_id, kind, pk):
    if kind not in RECORDS:
        raise Http404
    model, _ = RECORDS[kind]
    user = get_object_or_404(User, pk=user_id)
    return user, get_object_or_404(records_for(user, model), pk=pk)


def journal_image_url(user, path):
    pk = UUID(path.strip("/").rsplit("/", 1)[-1])
    return reverse("admin-journal-image", args=[user.pk, pk])


def linked_places(user, records):
    ids = {node["place_id"] for record in records if isinstance(record, Route)
           for node in record.points if "place_id" in node}
    return dict(records_for(user, Place).filter(pk__in=ids).values_list("pk", "name"))


@staff_page
@require_GET
def users(request):
    query = request.GET.get("q", "").strip()[:150]
    accounts = User.objects.order_by("username")
    if query:
        accounts = accounts.filter(
            Q(username__icontains=query) | Q(email__icontains=query)
            | Q(first_name__icontains=query) | Q(last_name__icontains=query)
        )
    page = Paginator(accounts, 25).get_page(request.GET.get("page"))
    return render(request, "admin/users.html", {"page": page, "query": query})


@staff_page
@require_http_methods(["GET", "POST"])
def create_user(request):
    form = CreateUserForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                account = form.save()
        except IntegrityError:
            if not User.objects.filter(username=form.cleaned_data["username"]).exists():
                raise
            form.add_error("username", "这个用户名已被使用。")
        else:
            return redirect("admin-user", user_id=account.pk)
    return render(request, "admin/create_user.html", {"form": form})


@staff_page
@require_GET
def profile(request, user_id):
    account = get_object_or_404(User, pk=user_id)
    places, routes = records_for(account, Place), records_for(account, Route)
    kind = request.GET.get("kind", "places")
    if kind not in RECORDS:
        raise Http404
    records = places.defer("markdown") if kind == "places" else routes.defer("points")
    page = Paginator(records, 20).get_page(request.GET.get("page"))
    return render(request, "admin/profile.html", {
        "account": account, "place_count": places.count(), "route_count": routes.count(),
        "kind": kind, "page": page,
    })


@staff_page
@require_GET
def note(request, user_id, kind, pk):
    account, record = record_for(user_id, kind, pk)
    context = {"account": account, "record": record, "kind": kind}
    if isinstance(record, Place):
        context["journal_html"] = journal.render(record.markdown, {
            "journal_image_url": lambda path: journal_image_url(account, path),
        })
    else:
        places = linked_places(account, [record])
        context["nodes"] = [{**node, "place": places.get(node.get("place_id"))} for node in record.points]
    return render(request, "admin/note.html", context)


def markdown_attachment(content, filename):
    response = HttpResponse(content, content_type="text/markdown; charset=utf-8")
    response.headers["Content-Disposition"] = content_disposition_header(True, filename)
    return response


@staff_page
@require_GET
def export_record(request, user_id, kind, pk):
    account, record = record_for(user_id, kind, pk)
    content = record_markdown(
        record, linked_places(account, [record]),
        lambda path: request.build_absolute_uri(journal_image_url(account, path)),
    )
    name = slugify(record.name, allow_unicode=True)[:72] or f"{kind}-{pk}"
    return markdown_attachment(f"{content}\n", f"{record.date}-{name}.md")


@staff_page
@require_GET
def export_user(request, user_id):
    account = get_object_or_404(User, pk=user_id)
    records = sorted(chain(records_for(account, Place), records_for(account, Route)),
                     key=lambda record: (record.date, record.pk, isinstance(record, Place)), reverse=True)
    places = linked_places(account, records)
    def image_url(path):
        return request.build_absolute_uri(journal_image_url(account, path))

    entries = [record_markdown(record, places, image_url, level=2) for record in records]
    username = account.get_username()
    content = f"# {inline_text(username)}的探索记录\n\n" + "\n\n".join(entries or ["暂无探索记录。"])
    filename = slugify(username, allow_unicode=True)[:72] or f"user-{user_id}"
    return markdown_attachment(f"{content}\n", f"{filename}-探索记录.md")


@staff_page
@require_GET
def image(request, user_id, pk):
    saved = get_object_or_404(JournalImage, owner_id=user_id, pk=pk)
    return HttpResponse(saved.data, content_type="image/webp")
