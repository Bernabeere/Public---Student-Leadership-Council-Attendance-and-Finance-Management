from django.contrib.auth.decorators import user_passes_test


def group_required(group_name):

    def check_group(user):

        return (
            user.is_authenticated
            and (
                user.is_superuser
                or user.groups.filter(name=group_name).exists()
            )
        )

    return user_passes_test(
        check_group,
        login_url='login'
    )


def groups_required(*group_names):
    """Allow a superuser or a member of ANY of the given groups."""

    def check_groups(user):

        return (
            user.is_authenticated
            and (
                user.is_superuser
                or user.groups.filter(name__in=group_names).exists()
            )
        )

    return user_passes_test(
        check_groups,
        login_url='login'
    )
