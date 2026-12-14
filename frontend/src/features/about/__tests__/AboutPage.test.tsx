import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { AboutPage } from "../AboutPage";
import "@/i18n";
import i18n from "@/i18n";

describe("AboutPage", () => {
  it("shows the editorial content and working navigation in English", async () => {
    await i18n.changeLanguage("en");
    render(
      <MemoryRouter>
        <AboutPage />
      </MemoryRouter>,
    );

    expect(
      screen.getByRole("heading", { level: 1, name: "ABOUT SUNFLOWER STUDIO" }),
    ).toBeInTheDocument();
    expect(screen.getByAltText("Sunflowers blooming in the field")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Our Purpose" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "What We Do" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Our Mission" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Who Can Use It" })).toBeInTheDocument();
    expect(
      screen.getByText(
        /Confirm important crop interventions with a qualified agricultural professional/,
      ),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Check Symptoms/i })).toHaveAttribute("href", "/check");
    expect(screen.getByRole("link", { name: /Diseases/i })).toHaveAttribute("href", "/diseases");
  });

  it("shows the same sections and navigation in Khmer", async () => {
    await i18n.changeLanguage("km");
    render(
      <MemoryRouter>
        <AboutPage />
      </MemoryRouter>,
    );

    expect(
      screen.getByRole("heading", { level: 1, name: "អំពី SUNFLOWER STUDIO" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "គោលបំណងរបស់យើង" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "អ្វីដែលយើងផ្តល់ជូន" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "បេសកកម្មរបស់យើង" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "អ្នកណាអាចប្រើប្រាស់បាន?" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /ពិនិត្យរោគសញ្ញា/i })).toHaveAttribute(
      "href",
      "/check",
    );
    expect(screen.getByRole("link", { name: /ជំងឺ/i })).toHaveAttribute("href", "/diseases");
  });
});
