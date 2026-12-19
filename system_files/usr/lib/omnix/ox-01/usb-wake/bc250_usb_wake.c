// SPDX-License-Identifier: GPL-2.0
/* The P3.00 BC-250 reports USB wake on GPE 0x0b, absent from its DSDT. */
#include <linux/acpi.h>
#include <linux/dmi.h>
#include <linux/module.h>
#include <linux/suspend.h>

#define USB_WAKE_GPE 0x0b

static bool armed;

static u32 handle_gpe(acpi_handle device, u32 number, void *context)
{
	/* Dispatch is only needed during a wake. Keep it off at runtime. */
	return 0;
}

static bool usb_wake_pending(void *context)
{
	acpi_event_status flags;

	if (!READ_ONCE(armed) ||
	    ACPI_FAILURE(acpi_get_gpe_status(NULL, USB_WAKE_GPE, &flags)))
		return false;
	if (!(flags & ACPI_EVENT_FLAG_STATUS_SET))
		return false;
	pr_info("bc250_usb_wake: USB wake event 0x0b asserted\n");
	return true;
}

static void disarm(void)
{
	if (armed) {
		acpi_set_gpe_wake_mask(NULL, USB_WAKE_GPE, ACPI_GPE_DISABLE);
		WRITE_ONCE(armed, false);
		acpi_clear_gpe(NULL, USB_WAKE_GPE);
	}
}

static int sleep_event(struct notifier_block *nb, unsigned long event, void *data)
{
	acpi_status status;

	if (event == PM_POST_SUSPEND) {
		disarm();
	} else if (event == PM_SUSPEND_PREPARE) {
		status = acpi_clear_gpe(NULL, USB_WAKE_GPE);
		if (ACPI_SUCCESS(status))
			status = acpi_set_gpe_wake_mask(NULL, USB_WAKE_GPE, ACPI_GPE_ENABLE);
		if (ACPI_FAILURE(status)) {
			pr_err("bc250_usb_wake: cannot arm USB wake (%s)\n",
			       acpi_format_exception(status));
			return NOTIFY_BAD;
		}
		WRITE_ONCE(armed, true);
		pr_info("bc250_usb_wake: armed GPE 0x0b for suspend-to-idle\n");
	}
	return NOTIFY_OK;
}

static struct notifier_block sleep_notifier = { .notifier_call = sleep_event };

static int __init bc250_usb_wake_init(void)
{
	acpi_event_status flags;
	acpi_handle s3;
	acpi_status status;
	int err;

	if (!dmi_match(DMI_BOARD_VENDOR, "ASRock") ||
	    !dmi_match(DMI_BOARD_NAME, "AMD BC-250") ||
	    !dmi_match(DMI_BIOS_VERSION, "P3.00") ||
	    ACPI_SUCCESS(acpi_get_handle(NULL, "\\_S3", &s3)))
		return -ENODEV;
	status = acpi_get_gpe_status(NULL, USB_WAKE_GPE, &flags);
	if (ACPI_FAILURE(status) ||
	    (flags & (ACPI_EVENT_FLAG_HAS_HANDLER | ACPI_EVENT_FLAG_ENABLED |
		      ACPI_EVENT_FLAG_WAKE_ENABLED | ACPI_EVENT_FLAG_ENABLE_SET)))
		return -EBUSY;

	status = acpi_install_gpe_handler(NULL, USB_WAKE_GPE, ACPI_GPE_LEVEL_TRIGGERED,
					  handle_gpe, NULL);
	if (ACPI_FAILURE(status))
		return -ENODEV;

	err = acpi_register_wakeup_handler(acpi_gbl_FADT.sci_interrupt, usb_wake_pending, NULL);
	if (err)
		goto remove_gpe;
	status = acpi_mark_gpe_for_wake(NULL, USB_WAKE_GPE);
	err = ACPI_FAILURE(status) ? -ENODEV : register_pm_notifier(&sleep_notifier);
	if (!err)
		return 0;
	acpi_unregister_wakeup_handler(usb_wake_pending, NULL);
remove_gpe:
	acpi_remove_gpe_handler(NULL, USB_WAKE_GPE, handle_gpe);
	return err;
}

static void __exit bc250_usb_wake_exit(void)
{
	unregister_pm_notifier(&sleep_notifier);
	disarm();
	acpi_unregister_wakeup_handler(usb_wake_pending, NULL);
	acpi_remove_gpe_handler(NULL, USB_WAKE_GPE, handle_gpe);
}

module_init(bc250_usb_wake_init);
module_exit(bc250_usb_wake_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("BC-250 P3.00 USB wake event for ACPI suspend-to-idle");
