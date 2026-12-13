from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("todo1", "0008_streak_ratings_and_todos"),
    ]

    operations = [
        migrations.AddField(
            model_name="streakcompletion",
            name="comment",
            field=models.CharField(blank=True, default="", max_length=500),
        ),
    ]
