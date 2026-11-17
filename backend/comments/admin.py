from django.contrib import admin

from .models import Comment

# comment_mentions has a composite primary key, which the Django admin cannot show
admin.site.register(Comment)
