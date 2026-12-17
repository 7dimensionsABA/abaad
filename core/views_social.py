"""الشبكة المهنية: المنشورات والتفاعل، والمجموعات، والمتابعة والتزكيات."""
import secrets
from datetime import timedelta

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Exists, OuterRef, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from . import network as N
from . import network_terms as T
from .access import audit, platform_required
from .models import (DISCIPLINES, ContentReport, Endorsement, Follow, GroupMember, Organization, Post, PostComment, PostLike,
                     ProGroup, ProProfile)
from .services import notify

POSTS_PER_DAY = 15
COMMENTS_PER_HOUR = 30
SKILLS = T.INTERESTS + T.SCOPES
SKILL_LABELS = dict(SKILLS)


def member(user):
    return user.is_authenticated and (user.is_platform or N.eligible(user))


def _staff(request):
    if not N.eligible(request.user):
        raise PermissionDenied("التفاعل في الشبكة المهنية للأخصائيين والمشرفين ومديري المراكز.")


def _back(request, default):
    nxt = request.POST.get("next") or request.GET.get("next") or ""
    if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}) and nxt.startswith("/"):
        return redirect(nxt)
    return redirect(default)


def _slug(prefix, model):
    while True:
        s = prefix + secrets.token_hex(4)
        if not model.objects.filter(slug=s).exists():
            return s


# ----------------------------------------------------------------- صلاحيات الرؤية
def my_group_ids(user):
    if not user.is_authenticated:
        return set()
    return set(GroupMember.objects.filter(user=user, status="approved").values_list("group_id", flat=True))


def is_group_admin(user, g):
    return user.is_authenticated and (g.owner_id == user.pk or g.members.filter(user=user, status="approved", is_admin=True).exists())


def can_see_group_posts(g, user):
    if user.is_authenticated and user.is_platform:
        return True
    if g.hidden:
        return False
    return g.privacy == "open" or g.pk in my_group_ids(user)


def can_see_post(post, user):
    if user.is_authenticated and (user.is_platform or user.pk == post.author_id):
        return True
    if post.hidden:
        return False
    if post.group_id and not can_see_group_posts(post.group, user):
        return False
    if post.visibility == "members" and not member(user):
        return False
    return True


def visible_posts(user):
    qs = Post.objects.select_related("author", "author__pro", "org", "group")
    if user.is_authenticated and user.is_platform:
        return qs
    qs = qs.filter(hidden=False).filter(Q(group__isnull=True) | Q(group__hidden=False))
    groups = my_group_ids(user)
    qs = qs.filter(Q(group__isnull=True) | Q(group__privacy="open") | Q(group_id__in=groups))
    if not member(user):
        qs = qs.filter(visibility="public")
    return qs


def annotate(qs, user):
    qs = qs.annotate(n_likes=Count("likes", distinct=True),
                     n_comments=Count("comments", filter=Q(comments__hidden=False), distinct=True))
    if user.is_authenticated:
        qs = qs.annotate(liked=Exists(PostLike.objects.filter(post=OuterRef("pk"), user=user)))
    return qs


# ----------------------------------------------------------------- النماذج
class PostForm(forms.ModelForm):
    deid = forms.BooleanField(label="أؤكد أن الحالة خالية من أي بيانات تعرّف بالطفل أو أسرته (الاسم، الصورة، المدرسة، المركز، التاريخ الدقيق).",
                              required=False)

    class Meta:
        model = Post
        fields = ["kind", "title", "body", "link", "visibility"]
        widgets = {"body": forms.Textarea(attrs={"rows": 4, "placeholder": "شارك خبرة، أو حالة تعليمية، أو سؤالاً مهنياً…"}),
                   "link": forms.URLInput(attrs={"dir": "ltr", "placeholder": "https://"}),
                   "title": forms.TextInput(attrs={"placeholder": "عنوان قصير (اختياري)"})}

    def clean(self):
        d = super().clean()
        if d.get("kind") == "case" and not d.get("deid"):
            self.add_error("deid", "الحالات التعليمية تُنشر دون أي بيانات تعرّف بالطفل. أكّد ذلك للمتابعة.")
        return d


class GroupForm(forms.ModelForm):
    class Meta:
        model = ProGroup
        fields = ["name", "about", "discipline", "country", "city", "privacy"]
        widgets = {"about": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        from .views_orgs import _geo_form
        self.fields["discipline"].choices = [("", "— كل التخصصات —")] + list(DISCIPLINES)
        _geo_form(self, self.instance.country)
        self.fields["city"].required = False

    def clean(self):
        from .views_orgs import _clean_geo
        return _clean_geo(self, super().clean())


# ----------------------------------------------------------------- المنشورات
def _post_orgs(user):
    if not N.eligible(user):
        return Organization.objects.none()
    return Organization.objects.filter(status="approved").filter(
        Q(owner=user) | Q(members__user=user, members__status="approved", members__is_admin=True)).distinct()


def _create_post(request, group=None):
    _staff(request)
    since = timezone.now() - timedelta(days=1)
    if Post.objects.filter(author=request.user, created_at__gte=since).count() >= POSTS_PER_DAY:
        messages.error(request, f"الحد {POSTS_PER_DAY} منشوراً في اليوم. حاول لاحقاً.")
        return None, PostForm(request.POST, prefix="p")
    if group and group.pk not in my_group_ids(request.user):
        raise PermissionDenied("انضم للمجموعة أولاً لتنشر فيها.")
    form = PostForm(request.POST, prefix="p")
    if not form.is_valid():
        return None, form
    post = form.save(commit=False)
    post.author, post.group = request.user, group
    oid = request.POST.get("as_org")
    if oid and not group:
        post.org = _post_orgs(request.user).filter(pk=oid).first()
    post.save()
    audit(request, "network_post", post.pk, post.title or post.body[:80])
    messages.success(request, "نُشر المنشور.")
    return post, None


def posts_public(request):
    f = request.GET
    tab = f.get("tab") if member(request.user) else ""
    form = None
    if request.method == "POST":
        post, form = _create_post(request)
        if post:
            return redirect("post_page", pk=post.pk)
    qs = visible_posts(request.user)
    if tab == "following" and request.user.is_authenticated:
        fol = Follow.objects.filter(follower=request.user)
        qs = qs.filter(Q(author__pro__in=fol.exclude(profile=None).values("profile")) |
                       Q(org__in=fol.exclude(org=None).values("org")) |
                       Q(group_id__in=my_group_ids(request.user)) | Q(author=request.user))
    if f.get("kind") in dict(Post.KINDS):
        qs = qs.filter(kind=f["kind"])
    q = (f.get("q") or "").strip()[:80]
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(body__icontains=q))
    posts = list(annotate(qs, request.user)[:40])
    can_post = N.eligible(request.user)
    return render(request, "core/posts_public.html", {
        "posts": posts, "f": f, "tab": tab, "kinds": Post.KINDS, "can_post": can_post, "can_act": can_post, "is_member": member(request.user),
        "form": form or PostForm(prefix="p"), "orgs": _post_orgs(request.user) if can_post else [],
        "groups": ProGroup.objects.filter(pk__in=my_group_ids(request.user), hidden=False)[:12], "nav": "network"})


def post_page(request, pk):
    post = get_object_or_404(Post.objects.select_related("author", "author__pro", "org", "group"), pk=pk)
    if not can_see_post(post, request.user):
        if not request.user.is_authenticated:
            return redirect(f"/login/?next=/pro/posts/{pk}/")
        raise Http404
    if request.method == "POST":
        return _post_action(request, post)
    plat = request.user.is_authenticated and request.user.is_platform
    comments = post.comments.select_related("user", "user__pro")
    if not plat:
        comments = comments.filter(Q(hidden=False) | Q(user_id=request.user.pk if request.user.is_authenticated else None))
    p = annotate(Post.objects.filter(pk=post.pk), request.user).first()
    return render(request, "core/post_page.html", {
        "post": p, "comments": comments, "can_act": N.eligible(request.user), "is_member": member(request.user),
        "own": request.user.is_authenticated and request.user.pk == post.author_id, "plat": plat, "nav": "network",
        "abs_url": request.build_absolute_uri(f"/pro/posts/{post.pk}/")})


def _post_action(request, post):
    a = request.POST.get("action")
    plat = request.user.is_authenticated and request.user.is_platform
    if a in ("hide", "unhide") and plat:
        post.hidden = a == "hide"
        post.save(update_fields=["hidden"])
        post.reports.update(resolved=True)
        audit(request, "network_post_" + a, post.pk)
        return _back(request, f"/pro/posts/{post.pk}/")
    if a == "delete" and (request.user.pk == post.author_id or plat):
        target = f"/pro/g/{post.group.slug}/" if post.group_id else "/pro/posts/"
        post.delete()
        messages.success(request, "حُذف المنشور.")
        return redirect(target)
    if a == "comment_delete":
        c = get_object_or_404(PostComment, pk=request.POST.get("cid"), post=post)
        if c.user_id == request.user.pk or post.author_id == request.user.pk or plat:
            c.delete()
        return redirect(f"/pro/posts/{post.pk}/#comments")
    if a == "comment_hide" and plat:
        c = get_object_or_404(PostComment, pk=request.POST.get("cid"), post=post)
        c.hidden = not c.hidden
        c.save(update_fields=["hidden"])
        c.reports.update(resolved=True)
        return _back(request, f"/pro/posts/{post.pk}/#comments")
    _staff(request)
    if a == "like":
        like, made = PostLike.objects.get_or_create(post=post, user=request.user)
        if not made:
            like.delete()
        elif post.author_id != request.user.pk:
            notify(post.author, f"أعجب {request.user.name} بمنشورك «{(post.title or post.body)[:50]}».", f"/pro/posts/{post.pk}/")
        return _back(request, f"/pro/posts/{post.pk}/")
    if a == "comment":
        body = (request.POST.get("body") or "").strip()[:1500]
        recent = PostComment.objects.filter(user=request.user, created_at__gte=timezone.now() - timedelta(hours=1)).count()
        if not body:
            messages.error(request, "اكتب التعليق أولاً.")
        elif recent >= COMMENTS_PER_HOUR:
            messages.error(request, "تعليقات كثيرة في وقت قصير. حاول بعد قليل.")
        else:
            PostComment.objects.create(post=post, user=request.user, body=body)
            to = {post.author} | {c.user for c in post.comments.select_related("user").exclude(user=request.user)[:20]}
            for u in to - {request.user}:
                notify(u, f"علّق {request.user.name} على «{(post.title or post.body)[:50]}».", f"/pro/posts/{post.pk}/#comments")
        return redirect(f"/pro/posts/{post.pk}/#comments")
    if a == "report":
        cid = request.POST.get("cid")
        c = get_object_or_404(PostComment, pk=cid, post=post) if cid else None
        ContentReport.objects.get_or_create(reporter=request.user, post=None if c else post, comment=c, resolved=False,
                                            defaults={"reason": (request.POST.get("reason") or "")[:300]})
        messages.success(request, "شكراً، وصل البلاغ لفريق أبعاد للمراجعة.")
        return redirect(f"/pro/posts/{post.pk}/")
    raise PermissionDenied


# ----------------------------------------------------------------- المجموعات
def groups_public(request):
    f = request.GET
    form = None
    if request.method == "POST":
        _staff(request)
        form = GroupForm(request.POST, prefix="g")
        if form.is_valid():
            g = form.save(commit=False)
            g.owner, g.slug = request.user, _slug("g", ProGroup)
            g.save()
            GroupMember.objects.create(group=g, user=request.user, status="approved", is_admin=True)
            audit(request, "network_group_create", g.pk, g.name)
            messages.success(request, "أُنشئت المجموعة. ادعُ زملاءك للانضمام.")
            return redirect("group_page", slug=g.slug)
    qs = ProGroup.objects.filter(hidden=False).annotate(
        n=Count("members", filter=Q(members__status="approved"), distinct=True))
    if f.get("discipline") in dict(DISCIPLINES):
        qs = qs.filter(discipline=f["discipline"])
    if f.get("city"):
        qs = qs.filter(city=f["city"].strip()[:100])
    q = (f.get("q") or "").strip()[:80]
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(about__icontains=q))
    mine = my_group_ids(request.user)
    return render(request, "core/groups_public.html", {
        "groups": list(qs.order_by("-n", "name")[:60]), "f": f, "mine": mine, "disciplines": DISCIPLINES,
        "cities": sorted(set(ProGroup.objects.filter(hidden=False).exclude(city="").values_list("city", flat=True))),
        "can_create": N.eligible(request.user), "form": form or GroupForm(prefix="g"), "nav": "network"})


def group_page(request, slug):
    g = get_object_or_404(ProGroup.objects.select_related("owner"), slug=slug)
    plat = request.user.is_authenticated and request.user.is_platform
    if g.hidden and not plat:
        raise Http404
    admin = is_group_admin(request.user, g)
    mine = g.members.filter(user=request.user).first() if request.user.is_authenticated else None
    form = None
    if request.method == "POST":
        a = request.POST.get("action")
        if a == "post":
            post, form = _create_post(request, group=g)
            if post:
                for m in g.members.filter(status="approved", is_admin=True).exclude(user=request.user).select_related("user"):
                    notify(m.user, f"منشور جديد في «{g.name}» من {request.user.name}.", f"/pro/posts/{post.pk}/")
                return redirect("group_page", slug=g.slug)
        elif a == "join":
            _staff(request)
            m, made = GroupMember.objects.get_or_create(
                group=g, user=request.user, defaults={"status": "approved" if g.privacy == "open" else "requested"})
            if made and m.status == "requested":
                for u in {g.owner} | {x.user for x in g.members.filter(is_admin=True, status="approved")}:
                    notify(u, f"طلب انضمام لمجموعة «{g.name}» من {request.user.name}.", f"/pro/g/{g.slug}/#members")
                messages.success(request, "أُرسل طلب الانضمام لمشرفي المجموعة.")
            elif made:
                messages.success(request, "انضممت للمجموعة.")
            return redirect("group_page", slug=g.slug)
        elif a == "leave" and mine:
            if mine.user_id != g.owner_id:
                mine.delete()
                messages.success(request, "غادرت المجموعة.")
            return redirect("group_page", slug=g.slug)
        elif a in ("approve", "remove", "make_admin", "unadmin") and (admin or plat):
            m = get_object_or_404(GroupMember, pk=request.POST.get("mid"), group=g)
            if m.user_id != g.owner_id:
                if a == "approve":
                    m.status = "approved"
                    m.save(update_fields=["status"])
                    notify(m.user, f"قُبل انضمامك لمجموعة «{g.name}».", f"/pro/g/{g.slug}/")
                elif a == "remove":
                    m.delete()
                else:
                    m.is_admin = a == "make_admin"
                    m.save(update_fields=["is_admin"])
            return redirect(f"/pro/g/{g.slug}/#members")
        elif a == "edit" and (admin or plat):
            form_g = GroupForm(request.POST, instance=g, prefix="g")
            if form_g.is_valid():
                form_g.save()
                messages.success(request, "حُفظت بيانات المجموعة.")
            else:
                messages.error(request, "تحقق من بيانات المجموعة.")
            return redirect("group_page", slug=g.slug)
        elif a in ("hide", "unhide") and plat:
            g.hidden = a == "hide"
            g.save(update_fields=["hidden"])
            return redirect("group_page", slug=g.slug)
        else:
            raise PermissionDenied
    see = can_see_group_posts(g, request.user)
    posts = list(annotate(visible_posts(request.user).filter(group=g), request.user)[:40]) if see else []
    members = g.members.select_related("user", "user__pro").order_by("-is_admin", "joined_at")
    return render(request, "core/group_page.html", {
        "g": g, "admin": admin or plat, "mine": mine, "see": see, "posts": posts,
        "members": members.filter(status="approved"), "requests": members.filter(status="requested") if (admin or plat) else [],
        "can_act": N.eligible(request.user), "form": form or PostForm(prefix="p"),
        "gform": GroupForm(instance=g, prefix="g") if admin else None, "plat": plat, "nav": "network"})


# ----------------------------------------------------------------- المتابعة والتزكيات
@require_POST
@login_required
def follow(request):
    _staff(request)
    kind, slug = request.POST.get("kind"), (request.POST.get("slug") or "")[:20]
    if kind == "profile":
        p = get_object_or_404(ProProfile, slug=slug)
        if p.user_id == request.user.pk or not N.can_view(p, request.user):
            raise PermissionDenied
        target, default, lookup = p, f"/p/{slug}/", {"profile": p}
    elif kind == "org":
        o = get_object_or_404(Organization, slug=slug, status="approved")
        target, default, lookup = o, f"/pro/o/{slug}/", {"org": o}
    else:
        raise Http404
    if request.POST.get("action") == "unfollow":
        Follow.objects.filter(follower=request.user, **lookup).delete()
    else:
        _, made = Follow.objects.get_or_create(follower=request.user, **lookup)
        if made and kind == "profile":
            notify(target.user, f"بدأ {request.user.name} متابعتك في الشبكة المهنية.", f"/p/{target.slug}/")
    return _back(request, default)


@require_POST
@login_required
def endorse(request, slug):
    _staff(request)
    p = get_object_or_404(ProProfile, slug=slug)
    skill = request.POST.get("skill")
    if p.user_id == request.user.pk or skill not in SKILL_LABELS or not N.can_view(p, request.user):
        raise PermissionDenied
    e, made = Endorsement.objects.get_or_create(profile=p, by=request.user, skill=skill)
    if not made:
        e.delete()
    else:
        notify(p.user, f"زكّاك {request.user.name} في «{SKILL_LABELS[skill]}».", f"/p/{p.slug}/#skills")
    return redirect(f"/p/{slug}/#skills")


def profile_ctx(p, user):
    """بيانات المتابعة والتزكيات والمنشورات لصفحة الملف المهني."""
    codes = [c for c in (list(p.interests or []) + list(p.scopes or [])) if c in SKILL_LABELS]
    counts = {r["skill"]: r["n"] for r in p.endorsements.values("skill").annotate(n=Count("id"))}
    by_me = set(p.endorsements.filter(by=user).values_list("skill", flat=True)) if user.is_authenticated else set()
    extra = [c for c in counts if c not in codes]
    skills = [{"code": c, "label": SKILL_LABELS[c], "n": counts.get(c, 0), "mine": c in by_me} for c in codes + extra]
    skills.sort(key=lambda s: -s["n"])
    posts = list(annotate(visible_posts(user).filter(author=p.user, org__isnull=True), user)[:5])
    return {"skills": skills, "followers": p.followers.count(),
            "following": user.is_authenticated and p.followers.filter(follower=user).exists(),
            "can_follow": N.eligible(user) and user.pk != p.user_id, "can_act": N.eligible(user), "recent_posts": posts}


def org_ctx(org, user):
    return {"followers": org.followers.count(),
            "following": user.is_authenticated and org.followers.filter(follower=user).exists(),
            "can_follow": N.eligible(user), "can_act": N.eligible(user),
            "recent_posts": list(annotate(visible_posts(user).filter(org=org), user)[:5])}


# ----------------------------------------------------------------- الإشراف
@platform_required
def reports(request):
    if request.method == "POST":
        r = get_object_or_404(ContentReport, pk=request.POST.get("rid"))
        a = request.POST.get("action")
        if a == "hide":
            obj = r.comment or r.post
            obj.hidden = True
            obj.save(update_fields=["hidden"])
            (ContentReport.objects.filter(comment=obj) if r.comment_id else ContentReport.objects.filter(post=obj, comment=None)).update(resolved=True)
            audit(request, "network_report_hide", r.pk)
        r.resolved = True
        r.save(update_fields=["resolved"])
        messages.success(request, "أُخفي المحتوى." if a == "hide" else "أُغلق البلاغ دون إجراء.")
        return redirect("platform_content_reports")
    return render(request, "core/content_reports.html", {
        "open": ContentReport.objects.filter(resolved=False).select_related("reporter", "post", "comment", "comment__post",
                                                                             "post__author", "comment__user"),
        "hidden_posts": Post.objects.filter(hidden=True).select_related("author")[:30], "nav": "platform"})
